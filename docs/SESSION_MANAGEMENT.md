# Session management

```mermaid
sequenceDiagram
    actor Browser
    participant UI as Streamlit session
    participant API as FastAPI
    participant DB as Identity store
    Browser->>UI: Sign in
    UI->>API: Credentials and workspace
    API->>DB: Throttle, verify account and membership
    API->>DB: Commit session, refresh digest and login event
    API-->>UI: Access JWT and one-time refresh secret
    UI->>API: Bearer request
    API->>DB: Resolve current session and membership
    API-->>UI: Scoped response or 401
    opt First 401 with credentials
        UI->>API: Refresh once
        API->>DB: Lock session, inspect old digest
        alt Already consumed
            API->>DB: Revoke family and record reuse
            API-->>UI: 401
        else Valid active session
            API->>DB: Consume digest and persist successor
            API-->>UI: New pair
        end
    end
```

Access tokens use PyJWT with only HS256, issuer resolveai, audience resolveai-api, type access, a random jti, user sub, session sid, iat and exp. The server requires all eight claims, checks time bounds, algorithm and identifiers and looks up the session and its active account and membership on every protected call. Access tokens carry no role or customer payload. The default lifetime is 15 minutes capped at the session deadline.

An opaque refresh value contains 48 random bytes encoded URL-safe plus a prefix. Only its SHA-256 digest persists. The server serializes refresh with a session row lock on PostgreSQL or a SQLite write transaction. A consumed digest revokes that whole session, including an already issued successor. The denial is raised after committing revocation. Other browser sessions survive. Coordinate one refresh at a time. A lost rotation response may require a new login. Refresh leaves earlier access JWTs usable until their short expiry or revocation. The seven-day absolute deadline never slides.

Logout and explicit revocation apply immediately to later requests. Password change verifies the current password and invalidates all sessions across memberships. Suspension and role edits replace authorization on the next request and revoke the affected tenant sessions. An already issued financial decision has independent evidence checks described in the [approval lifecycle](SECURITY_ARCHITECTURE.md). Rotating the signing key alone invalidates JWTs but leaves refresh credentials valid.

Streamlit keeps credentials in private per-session server memory. No credential cookies, shared resource cache or URL token is used. A fresh UI process requires login. On the next interaction after expiry the UI attempts one refresh, retries once and clears stale credentials, conversation, review selection, drafts and query state on authentication failure. Signing out clears local state. Closing a tab is not revocation. If the service is unavailable, revoke outstanding sessions after recovery. The API remains the authority even if the browser still displays an old view.
