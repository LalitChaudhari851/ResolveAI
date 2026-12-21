# Sign-in and identity

A User is a login with a random ID, normalized unique email, Argon2id hash, account status, failure count, last sign-in and credential-change time. Membership is a composite user and tenant grant. A customer membership must reference a unique customer in that tenant. Staff grants cannot carry a customer ID. Financial ownership stays with the tenant and customer. Creating business data never creates credentials. Revision 0004 follows 0003 and adds six tables. Role grants are a closed mapping in `src/services/security.py`.

```mermaid
erDiagram
    USER ||--o{ TENANT_MEMBERSHIP : holds
    TENANT ||--o{ TENANT_MEMBERSHIP : scopes
    CUSTOMER o|--o| TENANT_MEMBERSHIP : links
    TENANT_MEMBERSHIP ||--o{ USER_SESSION : authorizes
    USER_SESSION ||--o{ REFRESH_TOKEN : rotates
    TENANT o|--o{ SECURITY_EVENT : scopes
    USER o|--o{ SECURITY_EVENT : acts
```

Security events use logical actor IDs to retain history. Login buckets use digests of source and normalized email keys, independent of account existence. UTC timestamps on identities, memberships and sessions follow the existing SQLAlchemy model conventions.

## Passwords and local accounts

Use the [exact startup commands](LOCAL_DEVELOPMENT_SETUP.md). The interactive `python -m src.backend.bootstrap` command requires a terminal, a local database, RESOLVE_ENV=local and RESOLVE_ALLOW_BOOTSTRAP=1. After migrating and seeding, the operator chooses four distinct passwords in a single transaction. Names are customer, support, manager and administrator at resolve.test, tenant 1. Only the customer links to customer 1. Rerunning skips existing accounts. No public registration or default credential exists. The operator is responsible for verifying account ownership before linking any record.

Passwords are 15–128 characters with at least eight distinct characters. Avoid account names, predictable strings and reused secrets. Argon2id uses a fresh salt per hash, upgrades the hash after successful verification if parameters changed and revokes all sessions on password change. Defaults are 65536 KiB, three iterations, one lane. The memory and iteration floors follow the [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). The built-in common password check is limited. No breach lookup is performed.

## Configuration

| Variable | Default and bounds |
|---|---|
| RESOLVE_ENV | Set local explicitly for bootstrap. Production removes interactive docs and schema. Both modes require a valid key and bearer authentication |
| RESOLVE_JWT_SECRET | Required server-only random URL-safe value, 43–256 characters, at least 16 distinct. Generate from 48 random bytes. Length checks alone cannot prove entropy |
| RESOLVE_ACCESS_SECONDS | 900, range 30–3600 |
| RESOLVE_SESSION_SECONDS | 604800, range 60–2592000 |
| RESOLVE_ARGON_MEMORY | 65536 KiB, range 19456–262144 |
| RESOLVE_ARGON_TIME / RESOLVE_ARGON_PARALLELISM | 3 and 1, ranges 2–10 and 1–8 |
| RESOLVE_LOGIN_LIMIT | 10 attempts per normalized email in five minutes, range 3–100. Successful sign-in resets that email bucket |
| RESOLVE_CONFIRM_BELOW / RESOLVE_SUPPORT_THROUGH | 25 and 100 USD. Positive, increasing thresholds with cent precision |
| RESOLVE_CUMULATIVE_POLICY | outstanding or confirmed. See [security design](SECURITY_ARCHITECTURE.md) |
| RESOLVE_APPROVAL_SECONDS | 86400, range 1–2592000 |
| RESOLVE_API_PORT | 8000, UI connects only to 127.0.0.1 |
| RESOLVE_DATABASE_URL / RESOLVE_PROVIDER | Dedicated SQLAlchemy URL, offline provider for demos |
| RESOLVE_OFFLINE_FIXTURES | Leave unset. Only internal tests or evaluations opt into fixture principals. Legacy demo flags never authenticate HTTP requests |

## REST contract

Use JSON and the loopback [OpenAPI document](http://127.0.0.1:8000/docs). Keep tokens in private memory. Never paste credentials into chat, a URL or a shared terminal. Resource access uses the Authorization bearer header. Only login and refresh return credential pairs.

| HTTP operation | Body or behavior |
|---|---|
| POST /v1/auth/login | email, password, tenant_id (default 1). Requested tenant must match an active membership. Returns access_token, refresh_token, token_type and expires_in |
| POST /v1/auth/refresh | refresh_token. Replace both tokens together |
| GET /v1/auth/me | Current account, effective role and tenant linkage |
| POST /v1/auth/logout, /v1/auth/logout-all | Revoke this session or all sessions of this login |
| GET /v1/auth/sessions, DELETE /v1/auth/sessions/{sid} | Active sessions within this tenant, revoke a specific owned session |
| POST /v1/auth/change-password | current_password and new_password. Reauthenticate afterwards |
| GET or POST /v1/admin/users | Paginated accounts or create with email, password, role and customer_id for customer only. Success returns 201 on creation |
| PATCH /v1/admin/users/{user_id} | role (support or manager for existing staff), membership_active, or both. Revokes affected tenant sessions |
| POST /v1/admin/users/{user_id}/disable or /enable | Single-membership non-admin accounts only. Suspend the local membership of a multi-tenant account instead |
| GET or DELETE /v1/admin/users/{user_id}/sessions | Active tenant sessions or bulk revocation for a permitted target |
| GET /v1/admin/security-events | Read-only tenant history. Same offset and limit pagination as users, default 0 and 25, limit at most 100 |

Invalid credentials, expired sessions and invalid tokens return generic 401. Permission failures use 403 and hidden resources use 404. Conflicts use 409, large bodies 413, malformed fields 422, throttling 429 and missing signing configuration or unavailable storage 503. The application error envelope contains error.category and error.message. Host checks run before routing. See [session handling](SESSION_MANAGEMENT.md) and [permissions](AUTHORIZATION_MATRIX.md).
