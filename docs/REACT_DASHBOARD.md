# Dashboard guide

[Setup](FRONTEND_SETUP.md) · [Implementation](PHASE_8_IMPLEMENTATION_REPORT.md)

| Workspace area | API surface |
|---|---|
| Sign-in and restoration | POST /v1/browser/login, refresh and logout. Existing /v1/auth/me, sessions and change-password |
| Customer overview, orders and payments | /v1/dashboard/counts, orders and orders/{id}, /v1/mock/refunds with idempotency key |
| Assistant | /chat, /v1/dashboard/threads and threads/{id}, persisted messages, execution results and links |
| Approvals | /v1/approvals, detail, history, approve, reject, cancel, confirm and resume. New amount filters and stable server sorting |
| Inbox | /v1/dashboard/inbox and inbox/{id}, PATCH /v1/operations/tickets/{id} |
| Knowledge | /v1/dashboard/library for the authorized local catalog, /v1/dashboard/tools for customer-authorized registry metadata |
| Manager | /v1/dashboard/analytics, activity, [inference](OBSERVABILITY.md) and /v1/operations/audit |
| Administrator | /v1/admin/users with role and email filters, role changes, enable, disable, membership, sessions and security-events |

The browser keeps access tokens in memory. Refresh tokens use path-limited HttpOnly SameSite Strict cookies on the same origin. The cookie selector is a random per-tab identifier in session storage. It cannot authenticate by itself. Requests require the configured origin and custom header. HTTPS origins set Secure. The server denies insecure production origins. A single in-flight renewal serves concurrent unauthorized requests within a tab. Sign-out removes the tab selector, credentials and query cache. Use separate browser profiles for isolation, since duplicating tabs may copy session storage.

The client displays approved server actions. The existing approval service still revalidates authority, ownership, balance and policy under lock. Only a completed record with a receipt ID is shown as a receipt. The browser does not execute tools or manage MCP servers.

## Demonstration

Use a fresh store. Ask **Where is my order 1001?**, **Can I return it?**, then **Refund order 1001 for damage.** Open the waiting request. Sign into another profile as support, inspect eligibility, payment, risk, balance and history. Record a review reason, approve and confirm. Refresh the customer request for the receipt. As manager inspect the updated totals, Agent Activity and Audit Logs. As administrator open Users and Security events. No administrative role grants settlement authority.

Analytics uses UTC creation cohorts. Refund activity plots completed receipts within the selected cohort by execution day. Approved values group positive decisions by currency. No artificial history, carrier predictions, SLA clock, assignment or simulated token streaming is added. Chat is request/response. Queue statuses are limited to the persisted lifecycle.
