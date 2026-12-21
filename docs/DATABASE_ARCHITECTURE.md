# Phase 2 | Database architecture

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

> Historical design. Phase 4 adds revision 0003 and human review. The former direct mock settlement endpoint now submits a proposal. See [current policy](HUMAN_IN_THE_LOOP.md), [API](APPROVAL_API.md) and [approval recovery](APPROVAL_RECOVERY.md) for current behavior.

The customer-facing paths still use the original LangGraph router and specialists. The database is now an explicit dependency. No application import creates a schema or loads fixtures. PostgreSQL with psycopg 3 is the target for contention and integration tests. An unset ResolveAI database URL deliberately selects a new SQLite file for local compatibility.

## Execution paths

```mermaid
flowchart TD
    UI[Streamlit] --> Turn[Shared turn handler]
    Chat[FastAPI chat] --> Turn
    Turn --> Graph[Existing router and specialists]
    Graph --> Tools[Scoped tool adapters]
    Tools --> C[Commerce service]
    Tools --> R[Pending refund request]
    API[Explicit mock refund API] --> F[Simulated settlement]
    F --> U[Refund transaction]
    R --> U
    C --> Repo[Owner-scoped repository]
    U --> Repo
    Tickets[Ticket list] --> Repo
    Repo --> DB[(PostgreSQL or SQLite)]
    Alembic[Explicit migration] --> DB
```

- [Configuration](../src/core/config.py) reads the project dotenv file and supplies a strict immutable identity. HTTP dependencies and the tool context pass a server-selected identity separately from model arguments. Streamlit uses the same defaults. Only synthetic use is supported. Everyone with access to one running instance shares its demo privileges. A session ID is never authentication.
- [Engine and transactions](../src/database/engine.py) create the default engine lazily, check PostgreSQL connections on checkout and cap the pool at eight persistent plus eight overflow connections. Each operation uses a new Session with transaction commit on normal exit and rollback on error. SQL parameters are hidden in SQLAlchemy exceptions. API shutdown disposes the default engine. Test fixtures own and dispose separate engines.
- [Repository](../src/database/repositories.py) requires tenant and customer for every business lookup. A missing resource and one belonging to another customer have the same public failure. Administrative schema and fixture commands are separate from user reads. There is no PostgreSQL row-level security or database account per tenant.
- [Commerce](../src/services/commerce.py) returns order and payment facts. A simulated payment must be pending, use a supported method and belong to an active order. Payment and audit changes commit together. [Refund processing](REFUND_TRANSACTION_DESIGN.md) has a distinct model-facing pending command and explicit synthetic settlement.
- [HTTP endpoints](../api.py) preserve `/health` and `/chat`. `GET /ready` checks migration revision and payment table access. `GET /v1/tickets` returns up to 50 scoped ticket summaries. Seeded tickets demonstrate relationships only. The existing escalation handler still issues a simulated reference.
- Request logs include generated request ID, a validated correlation UUID or fallback ID, operation, elapsed milliseconds, HTTP status, success and error category. The response trace includes safe status fields and order IDs. Customer names are removed before the order specialist receives results. Raw payment method inputs, free-text reasons, provider exceptions and validation bodies are excluded from client traces. Redaction patterns cannot guarantee recognition of all personal text. Use synthetic input only.

## Relational model

```mermaid
erDiagram
    TENANTS ||--o{ CUSTOMERS : owns
    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ IDEMPOTENCY_RECORDS : scopes
    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o| PAYMENTS : has
    PAYMENTS ||--o{ REFUNDS : funds
    ORDERS ||--o{ SUPPORT_TICKETS : concerns
    ORDERS ||--o{ AUDIT_EVENTS : records
    TENANTS {
        int tenant_id PK
        string name
    }
    CUSTOMERS {
        int tenant_id PK
        int customer_id PK
    }
    ORDERS {
        int tenant_id PK
        int order_id PK
        int customer_id FK
        numeric amount
        string currency
        string status
    }
    ORDER_ITEMS {
        int item_id PK
        int order_id FK
        numeric unit_price
        int quantity
    }
    PAYMENTS {
        int payment_id PK
        int order_id FK
        string reference
        numeric amount
        numeric refunded
        string status
    }
    REFUNDS {
        int refund_id PK
        int payment_id FK
        numeric amount
        numeric payment_amount
        string reference
        string status
    }
    SUPPORT_TICKETS {
        int ticket_id PK
        string subject
        string status
    }
    AUDIT_EVENTS {
        int event_id PK
        string operation
        string reference
    }
    IDEMPOTENCY_RECORDS {
        int tenant_id PK
        int customer_id PK
        string operation PK
        string key PK
        string fingerprint
        string response
    }
```

The diagram abbreviates composite FKs and timestamps. [Mappings](../src/database/models.py) and [revision 0001](../migrations/versions/0001_core.py) contain the full constraints.

| Invariant | Enforcement |
|---|---|
| Resource ownership | Orders reference tenant/customer. Items, tickets and audit rows reference tenant/customer/order. Payment and refund joins also bind monetary facts |
| One payment per order | Unique tenant/order. Composite FK requires order amount and currency equality. Separate tenant/reference uniqueness |
| Exact money | Python Decimal, PostgreSQL NUMERIC(14,2), SQLite signed integer cents. Input uses decimal strings. USD, INR and EUR use the same two-place policy. Items inherit order currency |
| Positive and bounded amounts | Order and line prices nonnegative, positive quantity and payment, refund greater than zero and no larger than the matching payment. Payment refunded total constrained by status |
| Business effects | One requested refund and one completed full-size refund per payment through filtered unique indexes. Cumulative partial totals are checked in the service under lock. See transaction notes |
| Replay and audit | Primary key includes tenant, customer, operation and key. A tenant, operation and event reference combination is unique. Success events are append-only by application convention, without database immutability controls |
| Time and indexing | Application-generated UTC timestamps. PostgreSQL timezone-aware instants normalized on read. SQLite naive storage interpreted as UTC. Owner, status and order indexes support scoped reads |

Static constraints do not enforce the sum of order lines or aggregate arbitrary direct SQL refund inserts. Restrict write access to service commands. Additional currencies, external processors, payment attempts and live identity require separate designs.

## Initialization, data preservation and rollback

Use [local setup](LOCAL_DEVELOPMENT_SETUP.md) for a fresh target. Alembic rejects overlapping unmanaged business tables. Never stamp or upgrade the original SQLite file. The older `SUPPORT_AGENT_DB_URL` is intentionally ignored. The old file and its credentials remain untouched.

1. Stop legacy writers. Create a consistent SQLite backup using SQLite's backup interface and store a restricted copy in an ignored project-local folder. Preserve the original and any WAL files. Check integrity before import. Never use a live database as the import source.
2. Review the snapshot manually and create an order-to-owner JSON map from trusted records. For example, `{"1001":{"tenant_id":1,"customer_id":1,"currency":"USD"}}` describes **one** order. Map every order exactly once. Never infer ownership from a name. Legacy currency and ownership are absent and require explicit decisions.
3. Run the dry run below first. It opens the snapshot in read-only mode. Ambiguous duplicate rows, unsupported states, missing owners or currencies, payment mismatches and imprecise values require review. No automatic rounding. Legacy SQLite floating-point values are read as decimal text representations. Precision already lost upstream cannot be reconstructed.
4. Point `RESOLVE_DATABASE_URL` at a **new empty isolated staging database**. Upgrade it. The explicit apply flag creates all business rows in a single transaction, refusing an already populated target. Placeholder refunds are omitted. Legacy meaningful refunds are interpreted as full amounts and keep source IDs in references. Reconcile existing history separately because the source lacks events, precise timestamps and individual refund amounts.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m src.backend.import_sqlite .local\legacy-copy.db .local\owners.json
# Only after reviewing the dry run and selecting an empty staging URL
& $py -m alembic upgrade head
& $py -m src.backend.import_sqlite .local\legacy-copy.db .local\owners.json --apply-to-empty-staging
```

5. Compare counts for orders, payments and meaningful refunds, group totals by currency and status, then sample per-owner denials and known demo orders. Keep staging isolated until all differences are resolved. Roll back by switching back to the untouched legacy application and snapshot **before accepting new writes**. With new writes, freeze and reconcile both histories first. Alembic downgrade drops tables. Test that path only on disposable schemas.
