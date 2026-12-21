# Authenticated approval API

Start the [single local API](LOCAL_DEVELOPMENT_SETUP.md). Use separate authenticated clients for customer and reviewer. Each posts its own credentials to `/v1/auth/login` and supplies its own access JWT in the Authorization bearer header. See [auth endpoints](AUTHENTICATION.md) and [the role matrix](AUTHORIZATION_MATRIX.md). No process role or role header is accepted.

1. Customer posts `{"message":"Refund order 1001"}` to `/chat`. Alternatively POST `/v1/mock/refunds` with a unique Idempotency-Key and `{"order_id":1001,"reason":"Return requested","amount":"79.99","currency":"USD"}`. Amounts are decimal strings. Intake creates a proposal only.
2. Read `GET /v1/approvals/{id}` with the returned approval_id. Use the current version. The scoped collection supports status, search, offset, limit and timezone-aware since and until filters.
3. A permitted reviewer posts `{"version":1,"reason":"Reviewed synthetic evidence"}` to `/v1/approvals/{id}/approve` or `/reject`. Substitute the actual version. The customer uses `/confirm` for an eligible low amount or `/cancel` while pending. A flagged request cannot be approved.
4. Inspect `GET /v1/approvals/{id}/history` and detail. Verify COMPLETED and the refund ID before recording success. The same actor repeating the identical decision is idempotent. Changed payloads or stale versions conflict.
5. Use `POST /v1/approvals/{id}/resume` after interruption and `POST /v1/approvals/expire-due` to process a scoped batch of up to 100 overdue requests. Resume never accepts an approval instruction. Revalidation failure requires a fresh proposal.

Use the [browser walkthrough](DEMO_SCENARIOS.md) for the same flow without handling tokens manually.
