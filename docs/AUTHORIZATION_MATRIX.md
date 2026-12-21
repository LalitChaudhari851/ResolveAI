# Permission and route inventory

Authority comes from the user's active membership in the session tenant. All four roles can manage their own sessions and password. Unlisted grants are denied. Support Agent is encoded as support, Administrator as administrator. A staff case is permitted across the active tenant. There are no assignment-based subqueues.

| Resource or action | Customer | Support agent | Manager | Administrator |
|---|---|---|---|---|
| Profile, password, own sessions | Own | Own | Own | Own |
| Orders and payment status | Own | Case evidence | Case evidence | — |
| Customer records | Own evidence | Tenant case evidence | Tenant case evidence | Account linkage only |
| Synthetic payment capture | Own eligible pending payment | — | — | — |
| Chat, messages, requests, traces, workflow inspection and recovery | Own | — | — | — |
| Submit refund, cancel pending | Own | — | — | — |
| Explicit confirmation below $25 | Own | — | — | — |
| Requests, search, decision history, receipts, expiry and review reconciliation | Own | Tenant | Tenant | — |
| Approve $25 through $100 inclusive | — | Yes | Yes | — |
| Approve above $100 | — | — | Yes | — |
| Reject | — | Standard | Tenant proposals | — |
| Flagged investigation | — | View | View or reject | — |
| View tickets | Own | Tenant | Tenant | — |
| Close or reopen tickets, review escalations | — | Tenant | Tenant | — |
| Operational metrics and approval audit | — | — | Tenant | — |
| List or create users and memberships | — | — | — | Tenant |
| Enable or disable accounts | — | — | — | Single-tenant targets |
| Suspend or restore membership, revoke staff or customer sessions | — | — | — | Tenant |
| Assign staff role | — | — | — | Support ↔ manager |
| Security events | — | — | — | Tenant |
| Elevate self, grant administrator, modify another administrator, approve own staff-required proposal | — | — | — | — |

No role may approve flagged payments or directly execute refunds. Creation supports linked customers and staff. Existing customer accounts cannot become staff by a role edit. New administrator provisioning and linking an existing login to another tenant are outside the HTTP interface. A user may have separate tenant memberships provisioned by a trusted operator.

## HTTP classification

| Class | Routes |
|---|---|
| Public minimal status | GET /health and /ready |
| Public credential exchanges | POST /v1/auth/login and /v1/auth/refresh with required credentials |
| Public local documentation | GET /docs, /docs/oauth2-redirect and /openapi.json outside production. ReDoc disabled |
| Authenticated self-service | GET /v1/auth/me and /v1/auth/sessions, DELETE /v1/auth/sessions/{sid}, POST /v1/auth/logout, /logout-all and /change-password under the auth prefix |
| Restricted to customer | POST /chat, /v1/mock/refunds and /v1/workflows/{id}/resume. GET /v1/orders, /v1/tickets, /v1/conversations, /v1/conversations/{session_id}, /v1/requests/{request_id} and /v1/workflows/{id} |
| Restricted to scoped customer, support or manager | GET /v1/approvals, /v1/approvals/{id} and its /history. POST /v1/approvals/expire-due and /v1/approvals/{id}/resume. POST suffixes /approve, /reject, /cancel and /confirm require the additional matrix grants |
| Restricted to support or manager | GET /v1/operations/tickets and PATCH /v1/operations/tickets/{tid} |
| Restricted to manager | GET /v1/operations/audit and /v1/operations/metrics |
| Restricted to administrator | All /v1/admin routes listed in the [auth contract](AUTHENTICATION.md) |

There is no raw checkpoint, unscoped user search, privileged registration or evaluation endpoint. SQL applies business ownership or tenant filters before aggregation and pagination. No client role, prompt, custom identity header or query parameter grants access.
