# Local threat model

Assets include credentials, signing material, session secrets, tenant data, message history, checkpoints, approvals, audit evidence and synthetic balances. Trust boundaries separate the browser, per-session Streamlit process state, loopback API, model proposals and database. Treat natural language, tool proposals, URL identifiers, client headers and persisted conversation text as untrusted input. Trust the local host operator, process environment, installed code and database administrator.

| Risk | Control and evidence | Remaining exposure |
|---|---|---|
| Credential disclosure or guessing | Salted Argon2id, generic failures, identity and source limits, safe errors and masked inputs. Authentication suite | No MFA, breached-password corpus or account recovery. Local process inspection remains privileged |
| Bearer theft or replay | Signed short JWT, live session lookup, rotating digest and reuse revocation, concurrency test | A stolen bearer works until expiry or revocation. No managed key rotation, TLS or hardware storage |
| Cross-tenant or cross-customer lookup | Composite schema relationships, scoped queries and isolated history, totals, audit and session tests | Application-enforced predicates. No PostgreSQL row-level security or independent review |
| Stale grants and administrator abuse | Deny by default, guarded target edits, disabled account checks, no admin financial rights, live approval verification | An administrator can provision staff and choose their initial password. No independent staff enrollment or dual control over role assignments |
| Tool injection or hidden identity | Closed plan schema, server context, repeated authorization and financial validation, offline evaluation | No live-model assurance. Redaction cannot classify arbitrary unlabelled secrets or all encodings |
| Split refund, replay or interruption | Locked cumulative calculation, immutable decision evidence, idempotency and receipt-first recovery tests | Synthetic processor only. Flagged cases require human handling. No independent reconciliation worker |
| Browser and resource abuse | Loopback, no CORS allowance, no auth cookies, response headers, size limits and SQL throttles | Local UI users share the API source budget. No full distributed admission control. Slow clients and unbounded history retention remain risks |
| Audit alteration or disclosure | Read-only scoped APIs, structured metadata, ORM append-only controls and correlation | No tamper-proof archive, retention job or external monitoring. Database administrators can modify records |

Login uses up to 100 source attempts per five minutes plus the email budget. Refresh uses a separate source budget of 200. The local Streamlit server shares its loopback source across browsers. Host and header checks do not provide transport encryption. Use synthetic data, private credentials and loopback only. Do not place real customer information in this environment.

For a suspected session compromise, revoke the affected session or all sessions, change the password, inspect tenant security events and reconcile receipts before resubmission. For signing-key exposure, take the local service offline, revoke outstanding sessions, replace the secret privately and verify login and readiness before reopening. Retain a consistent snapshot for investigation. A historical approval without authenticated binding cannot be adopted automatically.
