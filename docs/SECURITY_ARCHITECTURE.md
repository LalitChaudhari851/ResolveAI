# Phase 5 security architecture

## Request boundary

FastAPI issues signed access JWTs and random refresh secrets. Streamlit is a loopback HTTP client. A login chooses an existing tenant membership. Each protected request reloads the current session and membership and resolves an immutable Actor. The customer projection carries server-selected user and session references excluded from business-owner serialization. Tenant and customer IDs form the repository scope. Service methods repeat live checks inside sensitive writes. Only a unique customer membership can own a customer scope.

SQL predicates apply before pagination, search, totals and aggregate metrics. Customer orders and payments require both owner keys. Staff receive case evidence, ticket and approval data limited by tenant. Server-side lookup returns 404 for hidden objects and 403 for inaccessible operations. Session lists filter both user and tenant. No shared results cache stores principal-dependent responses.

Only loopback hosts are accepted. TestClient adds testserver under the test environment. No cross-origin permissions are granted. HTTP request bodies are bounded to 64 KiB including streamed requests. Responses include no-store, nosniff, frame denial, restricted camera, microphone and geolocation, no-referrer and a limited CSP. Authorization uses bearer headers. The application issues no authentication cookies. Keep Streamlit's built-in XSRF and origin protections enabled. Use the documented Uvicorn command to disable forwarded-header trust and raw URL access logs. These settings target a private workstation.

## Tool authority

The orchestrator runs authenticated chat only for customers. An immutable principal is held on the server-side run across parallel tasks. Typed planner output cannot supply identity. Each worker checks a closed tool registry, current grant and session. The deterministic planner rechecks proposed writes and typed arguments. Resource queries use the stored customer scope. Task results, previous messages and checkpoint content cannot confer authority.

| Tool family | Grant and scope | Effect and guard |
|---|---|---|
| status, track, details, history, investigate, cancel | orders, owner | Read evidence. Cancellation inquiries can escalate |
| payment, transactions, reconcile | payments, owner | Read bounded payment evidence |
| eligibility, refund_status, return, replacement | refund.request, owner | Read eligibility and policy. No refund effect |
| policy, escalate | chat, customer | Read policy or route to ticket creation. Ticket writes recheck identity, link the workflow and deduplicate |
| pay | payments, owner | Synthetic capture only after deterministic intent and payment-state checks. Stored transaction key and audit |
| propose | refund.request, owner | Persist a versioned proposal and interrupt. Requires explicit confirmation or reviewer action before settlement |
| settle | No authenticated grant | Internal offline recovery fixture only. Authenticated settlement is a separate deterministic approval service |

All graph tasks have bounded inputs, workflow events and scoped traces. The legacy tool adapter has no implicit HTTP identity. Browser credentials are never injected into agent state. Workflows retain a user reference and business ownership, with current session context provided separately at runtime. Only structured API authentication accepts credentials. Pattern filtering reduces the risk of pasted credentials in free text. Do not put secrets in messages, reasons or aliases.

## Approval and settlement

```mermaid
sequenceDiagram
    actor C as Customer
    participant G as API and graph
    participant S as Approval service
    participant DB as SQL
    actor R as Reviewer
    C->>G: Authenticated refund request
    G->>S: Typed proposal and trusted owner
    S->>DB: Lock payment, compute cumulative tier, save proposal
    G->>DB: Persist checkpoint and wait
    R->>S: Authenticated decision, version and reason
    S->>DB: Lock request, validate reviewer, save decision
    S->>G: Resume stored workflow
    G->>S: Claim and reconcile
    alt Verified receipt exists
        S->>DB: Link prior receipt, no money write
    else No receipt
        S->>DB: Lock authority and payment, recompute policy
        alt Grant or evidence invalid
            S->>DB: Record failed revalidation and reason
        else Still authorized
            S->>DB: Commit refund, balance, audit and receipt together
            S->>DB: Finalize status and receipt link
        end
    end
    C->>G: Read owned receipt or outcome
```

The approver must differ from the requester for staff decisions. Owner confirmation for a low amount is explicit. The request stores a user reference. The decision records the reviewer and effective role. A reviewer session ending does not erase a durable grant. Before any new effect the service locks current accounts and memberships, checks requester ownership and workflow binding, verifies the exact recorded reviewer role and reapplies authorization. A suspension, disabled account or changed role at execution prevents payment. The terminal REVALIDATION_FAILED outcome requires a new proposal. A prior verified receipt is reconciled first, even after authority changes. Interrupted execution has no automatic background retry.

### Cumulative policy

On proposal and again before settlement, lock the order and payment. PostgreSQL uses row locks at READ COMMITTED. SQLite uses BEGIN IMMEDIATE. Compute the lesser of the original payment and the sum of completed refunds in the payment counter, this candidate and other unexpired qualifying proposals for the same tenant, owner and payment. Exclude this request from the other rows. An executing request with a committed receipt is already in the counter. A rejected, failed, cancelled or expired proposal contributes nothing. Outstanding proposals influence risk and do not reserve money. Existing eligibility and balance checks still apply. Concurrent identical active amounts are rejected as duplicates.

The default outstanding mode counts pending, approved and executing proposals. The confirmed option excludes undecided pending amounts. Both modes count completed effects and still reprice the grant under lock. A change in tier, risk, policy version or captured balance invalidates stale evidence. For a $150 payment, $20 requires confirmation, the next $15 takes exposure to $35 and needs staff, then $70 brings exposure to $105 and needs a manager. Concurrent $60 and $50 proposals push exposure to $110. A stale support grant cannot settle. Only USD is supported. Flagged activity requires manual investigation and cannot be automatically settled.

## Evidence and limitations

Security events record tenant where known, actor where available, UTC time, resource, correlation ID, reason and outcome. Unknown login targets have no assigned tenant. Credentials, signing material and request bodies are excluded. Admin security history and manager approval history have distinct read-only APIs. The ORM rejects event edits and deletes. Direct database administrators remain trusted. A storage failure can prevent denial logging. See [threat model](THREAT_MODEL.md), [matrix](AUTHORIZATION_MATRIX.md) and [sessions](SESSION_MANAGEMENT.md).
