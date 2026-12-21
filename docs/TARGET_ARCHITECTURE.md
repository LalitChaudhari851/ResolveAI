# ResolveAI | Multi-Agent Customer Support & Operations Platform

**Proposed design, Phase 1.** Ship a Windows-friendly modular monolith with one FastAPI process and PostgreSQL. Demonstrate a synthetic order lookup, refund proposal, manager decision, restart, safe retry and final receipt from the same ticket. No external payment rail. Keep the current Streamlit entry point as a compatibility client until React reaches parity.

## Boundaries and dependency direction

```mermaid
flowchart TB
    ST[Streamlit adapter] --> API
    WEB[React customer and staff views] --> API
    API["FastAPI / validated principal and request ID"] --> CASE["Application services / tickets and commands"]
    CASE --> GRAPH["LangGraph / bounded plan and handoffs"]
    GRAPH --> ROLES["Order, refund, payment, policy and escalation handlers"]
    ROLES --> GUARD["Permission and argument checks"]
    GUARD --> DOMAIN["Deterministic domain services"]
    CASE --> DOMAIN
    DOMAIN --> SQL["SQLAlchemy unit of work"]
    SQL --> PG[(PostgreSQL)]
    GRAPH --> SAVE["Postgres checkpoint saver"]
    SAVE --> PG
    GRAPH --> VERIFY["Evidence and completion checks"]
    GRAPH --> MODEL["Typed model gateway"]
    MODEL --> G[Groq via LiteLLM]
    MODEL -. optional .-> L[Local Ollama]
    MODEL --> FAKE[Offline scripted adapter]
    GUARD --> RET["Versioned policy reader"]
    RET -. optional .-> R[(Redis)]
    RET -. later .-> RAG[TrustRAG]
    MCP["Optional scoped MCP interfaces"] -.-> GUARD
    CASE --> OBS["Redacted JSON and optional Langfuse spans"]
    PG -. outbox .-> JOB["Notification dispatcher / optional Celery"]
```

| Module to introduce | Owns | Forbidden dependency or behavior |
|---|---|---|
| `src/api/` and thin root `api.py` | Request schemas, auth dependencies, error mapping, pagination, lifespan | No direct agent-selected SQL, amounts or role overrides |
| `src/application/` | Turn coordinator, principal, idempotency, decision commands and recovery | No network call inside a business transaction |
| `src/domain/` | Money, eligibility, transitions, permissions, SLA and outcome rules | No FastAPI, LangGraph or provider imports |
| `src/backend/` | SQLAlchemy mappings, scoped repositories, unit of work, seed CLI | No import-time DDL, seeding, global test session or internal commits in repositories |
| `src/workflows/` and existing `src/agents/` | State, prompts, validated plan, specialist adapters and verification | Never issue ledger writes from a tool loop |
| `src/integrations/` | LiteLLM, policy adapters, optional MCP, tracing and notifications | No business authority or credentials in model payloads |

Start with **synchronous** SQLAlchemy 2 sessions, psycopg 3, FastAPI synchronous handlers and a compatible synchronous PostgreSQL checkpointer. One session per short transaction, bounded pools, separate saver connections. Avoid event-loop policy workarounds on Windows. Use an explicit worker limit and account for all pools across replicas before scaling. Keep SQLite for fast legacy tests. PostgreSQL is the acceptance environment for concurrency. Apply Alembic and saver setup as explicit versioned deployment steps before serving traffic.

## Data model and invariants

| Entity group | Keys and controls |
|---|---|
| tenants, users, memberships, customers | UUID primary keys, active membership unique per tenant/user/role, owner linked by tenant and customer key, never by display name |
| orders, payments, payment_events | Unique tenant/order reference, tenant/order foreign key, one canonical payment per order for MVP, unique provider event per tenant, explicit statuses and version. Synthetic transactions only |
| tickets, messages, runs | Unique opaque server thread per ticket, customer and optional validated order, unique sequence per ticket, run ID, lease expiry, fencing generation, safe processing outcome and timestamps |
| refund_requests, approvals | Immutable action ID per proposal, tenant/order/payment references, original customer and proposer, reason code, amount, currency, policy revision, order/payment versions, decision actor, reason, expiry and version |
| refund_ledger | Immutable mock receipt with unique tenant/action and unique tenant/payment for one full refund. Preserve original paid amount. Constrain remaining balance between zero and paid amount |
| requests, audit_events, outbox | Unique tenant/actor/operation/idempotency key with canonical payload hash and stable result reference. Append-only audit with actor, action, before/after codes, time and run. Unique notification key by event and channel |
| policies, evidence | Versioned tenant visibility, locale, effective range, source, chunk ID and excerpt hash. Persist cited IDs and revision for review |

Use composite tenant references throughout and index customer ticket history, reference lookups, pending approvals by expiry, messages by sequence and events by run. Use Decimal and fixed-scale NUMERIC for a declared two-decimal demo currency, serialize decimal strings, and reject unsupported scales. Compute amounts exclusively from stored payment facts. An absent payment, balance mismatch, unsupported currency or missing ownership blocks execution. Treat existing placeholder `none` as absence when migrating. Preserve prior completed and requested history with explicit provenance. Quarantine unmappable owners, inconsistent amounts and statuses for review. Never erase the SQLite source.

### State and request contracts

- Ticket state moves from open to processing, then awaiting information, awaiting approval, assigned, resolved or failed. Track outcome separately, including insufficient evidence, denied, dependency failure, declined, expired and fulfilled. A durable ticket is required before claiming handoff. A proposed SLA assigns high priority to duplicate charges, normal priority to order questions and a due time from a versioned tenant schedule. Persist assignment, acknowledgement and breach events. A local inbox is the default notification destination.
- Typed Pydantic v2 input models forbid extra fields, strip whitespace and bound message, list and reason lengths. `POST /v1/tickets` and `POST /v1/tickets/{id}/messages` require `Idempotency-Key`. Return ticket, run, outcome, safe reply, citations, next action and public receipt reference where applicable. `GET /v1/tickets/{id}` restores state. Preserve `/chat` as a compatibility adapter mapping authorized sessions to tickets. Remove sensitive traces from customer responses.
- Managers use `GET /v1/approvals?status=pending`, `POST /v1/approvals/{id}/approve` or `/reject` with expected version, decision reason and request key. No client-supplied amount or thread. A durable decision awaiting resume returns 202 and a status URL. Replay returns the stored result or current linked state. Use 409 for conflicting decisions, changed bodies under one key or busy runs, 422 for invalid inputs, 429 for quotas and 503 for unavailable required storage. Keep `/health` for liveness, add `/ready` for required DB, migration and checkpoint readiness.
- Staff endpoints expose assigned queues, paged timeline, reassignment, resolution, events and tenant-scoped dashboard aggregates. Include only fields allowed for the viewing role. The React customer view shows ongoing messages, order cards, evidence, waiting state and mock receipt. The operations view shows queue age, SLA, approval facts, stale-state warnings and audit timeline. Disable repeated submissions while pending and refetch after conflicts. Design for keyboard navigation, mobile layouts, loading, empty, denied and offline states.

## Refund protocol

**MVP assumption:** one full refund per delivered, paid synthetic order with positive intact balance and no active or completed refund. Require explicit customer intent and a reason before proposal. An eligibility question never opens an approval. All proposals need independent manager review. Return condition and time-window rules require business sign-off and delivery timestamps before use. A policy excerpt cannot silently introduce a financial rule.

```mermaid
sequenceDiagram
    actor C as Customer
    participant A as API and services
    participant G as Graph and saver
    participant D as PostgreSQL
    actor M as Manager
    C->>A: Request full refund with key and reason
    A->>D: Authorize owner, reserve request and run
    A->>G: Invoke durable ticket thread
    G->>A: Propose for validated order
    A->>D: Lock payment, check facts, persist proposal and audit
    G->>G: Checkpoint then interrupt in separate node
    A-->>C: Awaiting approval
    M->>A: Decide with expected version and key
    A->>D: Authorize, lock decision, persist event and resume work
    A->>G: Resume original thread with approval reference
    G->>A: Reload decision and original customer context
    A->>D: Lock rows and revalidate within transaction
    alt Approved and unchanged
        A->>D: Insert unique mock receipt, update balance, audit and outbox
    else Rejected, expired or changed
        A->>D: Record reason and zero monetary effect
    end
    A-->>M: Return recorded outcome
    C->>A: Read ticket or retry request
    A-->>C: Same outcome and receipt if executed
```

1. Authenticate, authorize and reserve the canonical request hash. A replay cannot create a second action. Independent keys for the same payment must still converge or conflict. Acquire one active run per ticket through a conditional update. Every write checks the current generation. Never hold locks across inference, an interrupt or human review.
2. Use a single explicit lock order across commands, e.g. request record, ticket, order, payment, refund request, approval. Check eligibility and insert a pending proposal under lock with a partial unique index on active tenant/payment requests. Enforce action uniqueness independently. Persist safe evidence and a pending event. An interrupt node has no preceding non-idempotent work. Resume uses the stored thread and a reference only. [LangGraph interrupt semantics](https://docs.langchain.com/oss/python/langgraph/interrupts) require replay-safe node design.
3. Compare pending status, expiry against database time, manager membership, proposer separation and version within the decision transaction. Persist approve/reject, audit and a durable resume job together. Expire unreviewed proposals on access or by scheduled sweep using the same lock. An expired decision cannot execute. Reapproval after material changes requires a new proposal.
4. On resume load original owner, current permissions, decision and immutable proposal from trusted storage. Lock affected rows, compare payment/order versions, delivery, policy revision, amount, currency and remaining balance. A stale or rejected action transitions to blocked, expired or rejected with no ledger effect. For valid approval, commit ledger, payment status, remaining balance, final state, audit and notification outbox together. Return existing receipt on replay. [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html) informs the fixed lock order. Unique constraints are the final guard.
5. If a crash precedes interrupt persistence, reconcile the proposal with the last checkpoint using the original action ID. If decision is durable but resume fails, retry the pending job. If a receipt exists but the graph did not finish, rebuild the answer from it. Reclaim expired leases with a higher generation, cap retries and route exhausted jobs to a review queue. Reject writes from stale workers. No guarantee of exactly-once delivery to external networks is assumed.

## Agent responsibilities and comparison baseline

A graph role can be a Python function. Start with a structured intent/slot model and deterministic specialist handlers. Add generation where varied language improves measured resolution.

| Role | Language work | Deterministic work, evidence and exit |
|---|---|---|
| Supervisor | Extract ordered intents, order reference, uncertainty and missing fields from bounded recent turns | Validate enum and plan, choose allowlisted handlers, clarify ambiguous references, sequence handoffs, reconcile completed tasks. A payment dispute precedes any refund |
| Order management | Interpret tracking, cancellation or missing parcel descriptions | Scoped status/details/tracking, delivery timeline and investigation ticket. Cancellation requests obey state checks. No unsupported cancellation claim |
| Refund and return | Identify inquiry versus request, extract reason, distinguish replacement | Check eligibility and proposal through services. Capture return/replacement as distinct requests. Human gate only for the requested action. No model execution path |
| Payment | Interpret failure or duplicate-charge narratives | Read scoped transaction events, compare IDs, amounts and totals, reconcile deterministically, open dispute on uncertainty. Sandbox-only payment with explicit user confirmation |
| Policy knowledge | Optional query reformulation and synthesis | Retrieve effective tenant policy, attach fixed citations, abstain or escalate on insufficient evidence |
| Escalation | Optional concise redacted summary | Persist ticket, priority, assignment, SLA and notification. Verify ticket ID before promising follow-up |
| Quality verification | Optional offline entailment review of generated prose | Compare claims, references, amounts, status and citations against authorized results. Verify all intents and pending work. Use safe templates or human review on mismatch |

Graph state carries schema version, ticket/run/action references, validated intents, current task, verified order reference, missing slots, evidence IDs, completed tasks, budget counters and public outcome. Inject principal and service handles at runtime. Store bounded redacted context and a summary with references. Never serialize tokens, credentials, raw provider objects or database sessions. Validate an explicit new order before changing memory. Ask when two candidates remain plausible.

**Single-agent baseline:** one model with the same permission-filtered tool schemas, shared domain rules, history budget and verification gate. It emits structured intent and proposed calls directly. Compare with a fixed-model supervisor and specialist graph, then the same graph with a calibrated routing policy. Keep the graph only where benefit justifies extra calls. See [evaluation design](TESTING_STRATEGY.md).

## Trust boundaries

| Principal | Allowed scope | Denied by default |
|---|---|---|
| Customer | Own orders, payments and tickets, propose own refund | Other customers, internal traces, decisions and execution |
| Support agent | Assigned tenant tickets, scoped investigation and proposal on behalf with recorded authority | Manager decisions, unrestricted exports |
| Manager | Tenant approval queue, evidence, approve/reject another actor’s proposal, staff oversight | Self-approval, amount edits, cross-tenant access |
| Administrator | Tenant membership, configuration and audit review | Automatic refund privileges. Require explicit manager grant and separation checks |
| Internal executor | Specific approved action, valid lease, DB-derived scope | Direct user/model invocation, changing proposal facts |

Use short-lived signed JWTs with fixed algorithm allowlist, issuer, audience, expiry and subject checks, active membership lookup and revocable rotating refresh sessions. Hash local passwords with Argon2id. Restrict login attempts. Use HTTPS and secure, HttpOnly, SameSite refresh cookies with CSRF protection. Keep browser access tokens in memory. Reject missing authentication with 401, prohibited functions with 403 and invisible resources uniformly with 404. Authorize every read, tool and command independently. [JWT best practices](https://www.rfc-editor.org/rfc/rfc8725.html) and [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) guide these checks.

Treat model output, user content, tool text and retrieved documents as untrusted data. Separate instructions from evidence. Validate exact tool names and typed arguments, reject tenant/actor overrides, restrict outbound endpoints and mask payment and customer identifiers. No arbitrary SQL, shell or URL tools. Render sanitized text, allowlisted citation links and safe results only. Define deletion and retention rules for transcripts, checkpoints and traces before shared deployment.

## Gateway, retrieval and operations

- **Models.** Provide a typed model port with offline fixtures by default in tests, opt-in [Groq via LiteLLM](https://docs.litellm.ai/docs/providers/groq) as primary live route and optional local Ollama if compatible with the required schema and tool mode. Validate capabilities during configuration. No Gemini or paid OpenAI dependency for normal development. Never silently select a billable or disallowed destination. Validate structured Pydantic results, permit one bounded repair, then clarify or persist a handoff.
- **Proposed starting limits.** Three tasks, six model attempts including fallback, eight tool calls including batched calls, 16 graph steps per active segment, 8,000 input and 1,000 output tokens per active turn, 30 seconds active time. Enforce before dispatch. Human wait is separate. Tune against data. Retry transient reads/inference with exponential backoff, jitter and a shared deadline. Open a per-provider circuit after repeated transient failures, probe half-open and recover on success. Never blindly retry a committed write. Use tenant/user rate limits and bounded concurrency. Add Redis counters when multiple workers require shared limits.
- **Telemetry.** Generate request IDs, propagate ticket/run/span IDs across agents, tools, checkpoints and outbox. Record model, prompt revision, attempt, outcome, duration, input/output tokens and cache state in sanitized JSON. Export optional redacted Langfuse traces only after opt-in. Track P50/P95, queues, budget exhaustion, stale decisions, duplicate conflicts and recovery. Compute estimates from versioned provider rates and actual usage, retain unknowns and separate local compute costs. Compare models on fixed held-out slices before enabling adaptive choices.
- **Policy.** Begin with reviewed versioned text and a deterministic reader. Define `search(query, trusted_scope, as_of, limit)` returning evidence IDs, revision, effective dates, approved excerpt and source. Validate the existing TrustRAG interface before writing an adapter. Optional Redis caches evidence IDs only using tenant, access scope, locale, corpus and ranker version and query digest. Recheck visibility and effective dates on hits. Use short TTL and direct retrieval on outage. Disable personalized, transactional and free-form response caching by default.
- **MCP.** When a second client exists, expose separate logical order, payment and policy tool catalogs from the same service layer. Discover only permitted schemas and authorize again on invocation using server-derived scope. Pin schemas, bound payloads, time out, audit and reject unknown tools. Begin read-only. No generic refund execution endpoint or delegated approval credential.
- **Background work.** Start with a recoverable DB outbox and a local dispatch command. Only add Celery and Redis broker when measured backlog or scheduled SLA checks demand workers. Claim by lease, deduplicate delivery, retry transient failures, dead-letter permanent errors and expose audited replay. On Windows keep optional workers in Linux containers. If Redis is down, durable business state remains in PostgreSQL.

[Implementation order and estimates](IMPLEMENTATION_ROADMAP.md) · [Reference implementation analysis](TICKETPILOT_COMPARISON.md)
