# Durable approval recovery

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

## Human interrupt and resume

```mermaid
sequenceDiagram
    participant G as LangGraph 1.0.10
    participant S as Scoped SQL saver
    participant A as Approval service
    participant H as Human
    G->>A: Create or recover proposal
    G->>S: Save completed graph step
    G->>G: interrupt with approval ID
    G->>S: Bind checkpoint and persist waiting response
    G-->>H: Waiting, no worker held
    H->>A: Submit authorized decision
    A->>A: Commit decision and event
    A->>G: Reopen workflow by trusted scope
    G->>S: Load last synchronous checkpoint
    G->>G: Command with internal wake-up signal
    G->>A: Resolve decision from locked rows
    A-->>G: Verified result or terminal refusal
```

The existing saver retains complete steps. The pre-interrupt node has already published the proposal result. Restoring that checkpoint re-enters the interrupt, then the runner supplies `Command(resume=True)` only for a recorded nonpending state. The signal grants no authority. The waiting timestamp extends the original deadline by time spent paused. Spent counters remain. There is no polling agent or sleeping review worker.

## Financial transaction recovery

```mermaid
flowchart TD
    D[Decision committed] --> C[Claim workflow and mark EXECUTING]
    C --> R{Existing receipt under approval key?}
    R -->|Yes| V[Verify refund ID, order, payment, owner, reference and amount]
    R -->|No| L[Lock order and payment]
    L --> P{Decision, clock, policy and evidence valid?}
    P -->|No| F[Expire, fail or request a fresh review]
    P -->|Yes| T[Commit payment, refund, audit and receipt together]
    T --> V
    V --> A[Record COMPLETED and receipt event]
    A --> W[Finish workflow and update assistant message]
    T -. crash before completion .-> R
```

The stable key is `approval:<approval_id>` under the tenant, customer and refund.mock operation. The refund reference equals the approval ID. The transaction shares the Phase 2 lock order and Decimal balance checks. A verified receipt is recovered before any attempt to spend again, including after expiration. Execution time is the committed refund record's creation timestamp.

| Interruption | Recovery behavior |
|---|---|
| Proposal persisted before graph save | Re-read the owner-scoped workflow proposal. Keep the original ID. Resume the interrupted customer turn |
| Waiting for review | Reopen the queue on the same database. The saved proposal and checkpoint survive connection disposal and process restart |
| Decision committed before resume | Replay the same decision or call the scoped resume endpoint |
| EXECUTING without receipt | Claim the interrupted workflow or wait for the lease to expire. Revalidate before the original amount can be processed |
| Financial commit before approval completion | Match the stored receipt and finish the approval. Never debit a second time |
| Approval completed before final graph save | Reuse the terminal request and regenerate the final customer message |
| Repeated terminal resume | Return the stored workflow result |
| Multiple recovery workers | One worker claims the generation. Competing requests can return a conflict or the stored response |

Handled failures mark the workflow interrupted for immediate reconciliation. Initial running leases extend five seconds beyond the original deadline. A claimed review resume uses a ten-second lease. A replacement worker must acquire the workflow lock and advance the generation. An old worker cannot begin a new settlement after its generation is fenced. If no receipt exists and the active execution budget is exhausted, processing fails closed.

## Operational steps

Use the [API commands](APPROVAL_API.md) to inspect the approval and workflow. For a lost customer response use `GET /v1/requests/{request_id}` with the original chat request ID. The legacy refund intake hashes its key internally, so repeat the exact intake request to retrieve its result. The customer can resume an interrupted conversation. Reviewers can use **Reconcile workflow** in the queue or the approval resume endpoint. If a claim is still active, allow its lease to expire before retrying. Inspect status and history before issuing any replacement request.

Expiration is applied during decision or execution checks, explicit review reconciliation and the bounded expiry sweep. **Refresh reviews** processes up to 100 due rows. The HTTP sweep is `POST /v1/approvals/expire-due`. No background scheduler, distributed failover, external payment reconciliation or automatic repair of inconsistent receipts is provided. The fault tests use real transactions and injected failures at defined boundaries. Loss of the database itself requires backup recovery.
