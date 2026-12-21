# Phase 2 | Refund transactions and idempotency

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

> Historical design. Phase 4 adds revision 0003 and human review. The former direct mock settlement endpoint now submits a proposal. See [current policy](HUMAN_IN_THE_LOOP.md), [API](APPROVAL_API.md) and [approval recovery](APPROVAL_RECOVERY.md) for current behavior.

**Scope.** All changes are synthetic. The specialist tool `initiate_refund` creates a pending request as before. Only the explicit `POST /v1/mock/refunds` command can perform simulated settlement. It cannot settle a pending request. The two commands are mutually exclusive for a pending payment claim. There is no approval or external payment integration. Use separate eligible fixtures for the two demos.

## Defect and fix

The former tool checked eligibility in one session and wrote in another. The [regression test](../tests/regression/test_refund_race.py) synchronizes both callers immediately after the old check. Before the fix both returned success for row 1, so the assertion failed with 2 versus 1. The new transaction never calls the old independent check. A second barrier at worker entry still forces concurrent attempts. Database state and successful response count are both asserted.

[The refund service](../src/services/refund_service.py) reads authoritative facts again inside the write transaction. A prior eligibility inquiry is advisory. There is no application mutex and no in-memory replay table.

```mermaid
sequenceDiagram
    actor A as Local caller
    participant API as FastAPI or tool adapter
    participant S as Refund service
    participant DB as SQL transaction
    A->>API: Request, amount optional, idempotency key
    API->>S: Trusted scope and validated command
    S->>DB: Begin and lock owned order then payment
    S->>DB: Insert scoped key on conflict do nothing
    S->>DB: Read stored fingerprint and response
    alt Same key and payload already committed
        DB-->>S: Original response
    else Same key with different fingerprint
        S->>DB: Roll back
        S-->>API: Conflict
    else New key
        S->>DB: Verify state, prior refunds and exact balance
        alt Ineligible or overdrawn
            S->>DB: Roll back including tentative key
        else Valid
            S->>DB: Insert refund and update payment for settlement
            S->>DB: Write audit and replay result
            S->>DB: Commit together
        end
    end
    API-->>A: Receipt, pending request or safe error
```

### Concurrency rules

1. Require the exact tenant and customer before reading or replaying business state. The order and payment rows are locked in this order across both payment and refund writers. PostgreSQL uses READ COMMITTED and `SELECT ... FOR UPDATE`. Concurrent writers for one payment serialize while unrelated orders can proceed. SQLite uses `BEGIN IMMEDIATE` before reading, serializing writers at database level. Keep transactions short and free of model calls.
2. Scope the primary key by tenant, customer, operation and case-sensitive key. Allowed keys are 1–128 ASCII letters, numbers, periods, colons, underscores or hyphens. The HTTP caller must supply the header. Legacy tools accept an optional keyword-only key and generate a fresh identifier for an unkeyed request. A retry without the same key receives duplicate protection but cannot retrieve a previous receipt by key.
3. SHA-256 covers the order, trimmed reason, explicit amount normalized to two decimals or null, and supplied currency or null. Omitted amount means **all remaining**. An omitted amount and an explicitly supplied equal amount are different payloads. A committed matching replay returns the saved response even after payment status changes. A changed body under the same accessible key yields 409. Ownership checks take precedence over replay. Requests rolled back before commit have no stored result.
4. Require delivery, a paid or partially refunded payment, positive amount, matching currency, no pending request and sufficient balance. Confirm the sum of completed refunds equals the payment counter. Rejected rows do not consume balance. Both newly requested and completed refunds must fit the remaining balance. A pending request blocks subsequent settlement. The service never computes money with a binary float.
5. For completed refunds add to `refunded` and derive partially refunded or refunded status. Pending requests leave the counter unchanged. Insert the audit row, link the same transaction reference and save the public response before commit. Per-payment filtered unique indexes independently prevent two full-size completed refunds or two pending requests. Aggregate partial safety depends on all writers using the locked service. Direct arbitrary SQL writes are outside this guarantee.
6. A DB error returns a sanitized 503. Retry uncertain outcomes with **the original key and body**. A lost response can be reconstructed after reconnect. There is no background recovery loop. The guarantee is a single local database effect for the tested operations, with no assertion about external money movement.

## API semantics

| HTTP | Meaning |
|---|---|
| 200 | Committed synthetic effect or identical replay. Compare refund ID and persisted facts |
| 404 | Missing or inaccessible resource |
| 409 | Conflicting key, blocked state, pending or duplicate claim, or insufficient remaining funds |
| 422 | Missing or invalid key, extra identity fields, unsupported currency, mismatched currency, amount supplied as a JSON number, precision or validation error |
| 503 | Storage failure or incomplete readiness |

On a fresh seed use 1001 for a 79.99 USD full refund, 1006 for a partial refund and 1009 for a tool proposal. 1002 is shipped and 1004 already has a request. Replaying the example creates no additional audit or settlement record.

```powershell
$params = @{
    Uri = 'http://127.0.0.1:8000/v1/mock/refunds'
    Method = 'Post'
    ContentType = 'application/json'
    Headers = @{ 'Idempotency-Key' = 'demo-1006-1' }
    Body = '{"order_id":1006,"amount":"12.34","currency":"USD","reason":"Damaged speaker"}'
}
Invoke-RestMethod @params
Invoke-RestMethod @params
```

### Validation boundary

[Contention tests](../tests/concurrency/test_refunds.py) release 100 application threads at a barrier. Each creates a separate SQLAlchemy session and checks out a connection from the bounded pool. This exercises concurrent requests with at most 16 simultaneous PostgreSQL connections per engine. It does not measure 100 simultaneously active SQL sessions or distributed replicas. The eight-way partial test intentionally requests 45.00 each against 79.99. [Storage tests](../tests/integration/test_storage.py) additionally check two partial debits consuming the exact balance, isolation, audit-insert failure, direct constraint violations and persisted replay after reconnect. [HTTP tests](../tests/integration/test_http.py) check the public contract.
