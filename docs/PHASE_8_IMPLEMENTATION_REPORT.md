# Phase 8 · React dashboard

Completed before Phase 7. See [Windows setup](FRONTEND_SETUP.md) and the [page, API and demonstration guide](REACT_DASHBOARD.md).

The frontend uses strict TypeScript, Vite, React Router, TanStack Query, Tailwind, local Inter, Lucide, Motion, Recharts, React Hook Form, Zod and restricted Markdown. Reusable controls and native dialogs live in frontend/src/ui. The npm lock pins the dependency tree. Streamlit remains available.

Added src/browser_api.py and src/dashboard_api.py, connected api.py, extended approval and admin queries, added tests/integration/test_dashboard.py and scripts/dashboard*. New reads use existing business tables and permission checks. Browser credentials rotate through a same-origin cookie bridge. The synthetic test harness includes an isolated SQL assertion unavailable in the application.

## Evidence

- Production build, type checking, five frontend unit tests and 14 targeted SQLite API and policy checks passed during implementation.
- Chrome Playwright passed with four separate contexts, session restoration, customer route denial, policy citation, reviewer reason requirement, receipt persistence, manager audit, account creation and disabling, theme and mobile logout. Corrected reduced-motion handling after a console warning. The rerun had no browser warnings, errors or failed HTTP responses.
- Order 1001 produced one proposal, one refund for USD 79.99, one idempotency entry and one refund audit record. Reviewer controls disappeared after execution.
- Customer overview checked at 1920×1080, 1440×900, 1366×768, 768×1024 and 390×844. Mobile drawer, composer, approval review and analytics checked at 390. [All 22 captures after integration](screenshots/) include [assistant](screenshots/assistant.png), [review](screenshots/approval.png), [receipt](screenshots/receipt.png), [manager](screenshots/manager.png) and [mobile](screenshots/assistant-mobile.png).

This is local synthetic QA using Chromium. Cross-browser parity, a formal accessibility audit, live retrieval, deployment and production load testing remain open. The application exposes recorded evidence only. Assignment, SLA data and streaming remain unavailable. Final shared regression results are in the Phase 7 report.
