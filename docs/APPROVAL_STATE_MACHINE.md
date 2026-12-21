# Approval state machine

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

Approval status records the authorization and fulfillment lifecycle. Workflow status describes execution and checkpoint availability. Refund status describes the financial record. A waiting proposal creates no refund row, audit debit or balance reservation.

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> APPROVED: reviewer grant or eligible customer confirmation
    PENDING --> REJECTED
    PENDING --> CANCELLED
    PENDING --> EXPIRED
    APPROVED --> EXECUTING
    APPROVED --> EXPIRED
    APPROVED --> REVALIDATION_FAILED
    EXECUTING --> EXPIRED
    EXECUTING --> FAILED
    EXECUTING --> REVALIDATION_FAILED
    EXECUTING --> COMPLETED
    COMPLETED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
    FAILED --> [*]
    REVALIDATION_FAILED --> [*]
```

`src/services/approvals.py` owns allowed transitions. A terminal request cannot be decided again. An identical submission by the same actor, using the original version, action and normalized reason, can retrieve or reconcile its prior result. The decision itself is never overwritten.

| Table | Invariants |
|---|---|
| approval_requests | One per workflow. Composite references bind the owner, conversation, workflow, order, payment, captured amount and currency. Amount is positive and bounded by proposal-time balance. A filtered unique index prevents two open proposals for the same payment and amount |
| approval_decisions | One immutable decision per approval. Stores reviewer, role, original version, action, timestamp, normalized reason and proposal fingerprint |
| approval_events | One entry per request version with owner, actor, role, previous and new status, reason, timestamp, correlation, workflow and optional refund ID |
| workflows and workflow_checkpoints | Authoritative graph execution and wait position, generation, counters and output. A checkpoint reference may become historical after terminal cleanup |
| refunds, payments, audit_events and idempotency_records | Financial source of truth. Reuse the existing transaction and scoped receipt key |

The proposal SHA-256 covers identity coordinates, workflow, conversation, approval ID, operation, order, payment, captured amount, balance, requested amount, currency, reason, risk, review level, policy version, requester, key and expiration. Display metadata, version and execution results can change independently. An ORM hook rejects ordinary proposal edits and audit modifications. Trusted database administration or bulk SQL can bypass ORM hooks. The digest provides consistency checking and does not protect against privileged database tampering.

## Concurrent decisions

```mermaid
sequenceDiagram
    actor A as Reviewer A
    actor B as Reviewer B
    participant DB as Approval row
    A->>DB: Lock pending request at version 1
    B->>DB: Attempt conflicting decision
    DB-->>A: Owner, permission, time and fingerprint verified
    A->>DB: Insert decision, event and version 2 atomically
    DB-->>B: Re-read version and winning decision
    DB-->>B: Replay identical action or return conflict
```

PostgreSQL uses READ COMMITTED with row locks. SQLite uses BEGIN IMMEDIATE for write transactions. The versioned SQLAlchemy update includes the previously read version. A single unique decision row, unique event versions and a unique financial receipt key enforce additional boundaries. The decision transaction ends before attempting graph resume. Competing claims for a workflow are fenced by its generation.

Distinct partial amounts can have separate requests. Settlement locks and checks the actual order and payment. Any balance change invalidates the earlier snapshot, even if the remaining amount would suffice. A new proposal must explicitly establish the new amount. No automatic substitution occurs.
