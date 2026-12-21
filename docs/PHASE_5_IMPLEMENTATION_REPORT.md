# Phase 5 implementation report

## Executive summary

One FastAPI application now authenticates users for one Streamlit application. Customer ownership is separate from login identity. Support and manager decisions are persistent and independently rechecked before any synthetic payment effect. Administration is a separate grant. Use a dedicated loopback environment with synthetic accounts only.

[Startup commands](LOCAL_DEVELOPMENT_SETUP.md) · [Ten-step demo](DEMO_SCENARIOS.md) · [Complete route and permission matrix](AUTHORIZATION_MATRIX.md) · [Authentication](AUTHENTICATION.md) · [Sessions](SESSION_MANAGEMENT.md) · [Design](SECURITY_ARCHITECTURE.md) · [Threat model](THREAT_MODEL.md)

## Measured comparison

The project-local pre-change run reproduced Phase 4 at 252 passed, 70 PostgreSQL variants, 0 failed or skipped, 233.34 seconds. Baseline statement coverage was 2640/2887 and branch coverage was 646/804. Results here use the same project branch configuration. PostgreSQL cases are included in the overall count.

| Metric | Phase 4 | Phase 5 | Verification |
|---|---|---|---|
| Collected | 252 | 311 | JUnit |
| Passed / failed / skipped | 252 / 0 / 0 | 311 / 0 / 0 | 1265.26 seconds by pytest, 1263.805 seconds in JUnit |
| PostgreSQL passed | 70 | 98 | Native 17.2 on dedicated loopback cluster, separate test schemas |
| Statement | 91.44% | 91.35% | 3411/3734 |
| Branch | 80.35% | 79.22% | 808/1020 |
| Combined | 89.03% | 88.75% | Coverage.py excludes tests, evaluation, scripts and migration code |
| Authentication | Process fixtures | Argon2id and signed JWT | Positive and negative API tests |
| Sessions | None | Rotating refresh, absolute expiry, revocation | Reuse, parallel rotation, logout and credential-change checks |
| Roles | Three process roles | Four live membership roles | Protected routes, cross-role and self-target denials |
| Tenant isolation | Synthetic scope | Authenticated tenant and owner | Case, workflow, search, trace, session and account probes |
| Tool access | Synthetic server owner | Live allowlist and deterministic write gates | Stale authority, closed arguments and scoped evidence |
| Reviewer authority | Process role | Identified reviewer, role rechecked | Paused grant invalidation and receipt reconciliation |
| Financial correctness | Locked idempotent effects | Retained with identity checks | SQL assertions after races and interrupted execution |
| Cumulative policy | Per request | Outstanding and confirmed modes | $150 fixture and concurrent exposure |
| UI | Separate role processes | One role-aware UI | AppTest including login, switching accounts, expiry, review and receipts |
| Offline strict / outcome per mode | 43/45 and 45/45 | 43/45 and 45/45 | Both modes used zero model tokens |
| Security | 5/10 | 8/10 | Local engineering assessment |
| Engineering maturity | 73/100 | 77/100 | Same ten-category rubric |

Combined coverage decreased by 0.28 percentage points, with 771 additional covered statements and 160 additional covered branches. New branches and UI paths increased the denominator. The full run took longer than the baseline under variable local load. No performance improvement is claimed.

## Architecture and changes

The former process role entered through local approval dependencies, direct Streamlit service calls, default customer scope and legacy tool fallback. The graph and SQL queries inherited that selected scope. The API now resolves a bearer session and current tenant membership. Streamlit uses only the API for business operations. Internal fixture scope is opt-in under test and evaluation. Neither old demo flag grants access. The offline harness has no HTTP authentication shortcut.

- Revision 0004 adds users, memberships, sessions, refresh digests, login throttles and security events without issuing any account or editing existing business tables. Customer and tenant foreign keys enforce owner linkage. The local bootstrap checks its environment, terminal and target before accepting private input.
- Password hashing, login throttling, rotation and live grants reside in the security service. Typed APIs expose only permitted fields. Readiness checks the signing key and schema. Audit events are scoped and sanitized. The administrator cannot confer administrator rights or approve refunds.
- Customer, reviewer, manager and administrator dashboards share one authenticated API. Existing conversation evidence, workflow ownership, trace filtering and recovery remain server-side. Stored workflow settings carry the user ID, never the bearer pair. The server resolves live authority when executing tasks.
- Approval decisions commit before resume. The execution service verifies any committed receipt before attempting a new effect, then checks the requester, reviewer, current policy, amount, prior exposure, version, risk and payment state. Stale decisions record a failure requiring a new request.
- PyJWT 2.15.1, argon2-cffi 25.1.0 and pinned bindings use the existing Python 3.12 environment. No global installation, external identity service or live model was used.

## Verification evidence

- The five new modules contribute 59 passing cases. There are 20 authentication cases, 14 authorization cases, 18 authenticated financial cases, four migration and bootstrap cases and three additional AppTest cases. Each of the 28 new database scenarios ran against SQLite and PostgreSQL.
- API and UI regressions cover Argon2id upgrades, bounded login attempts, invalid signature and claim rejection, concurrent refresh rotation, family revocation, expiry, logout, password changes, disabled accounts, tenant isolation, role edits, ticket updates, dashboard restrictions and credential exclusion from persisted messages and checkpoints.
- A separate ephemeral Uvicorn server bound to 127.0.0.1 exercised the actual Streamlit HTTP client through AppTest on a fresh SQLite database with no offline identity switch. Health, readiness and local docs returned 200. Without a bearer, approvals returned 401 even with both legacy flags set. Four accounts signed in and signed out. The reviewer approved a customer request, the customer retrieved the receipt, and manager and administrator history views loaded. The temporary server stopped. No interactive browser inspection or public deployment was performed.
- Alembic reported a single 0004 head. Both database variants verified schema checks and retention of a Phase 4 pending request and checkpoint without creating credentials. Bootstrap was tested using a simulated terminal and generated passphrases. No reusable user passwords were generated for the operator.
- pip check found no broken requirements. Ruff lint and format checks passed on 85 files. Starlette TestClient still reports one AnyIO deprecation warning.
- The first combined run returned 310 passes and a privacy assertion failure. A read-only check of that test database confirmed that only a randomly generated conversation ID contained the three-digit probe. Neither message contained the probe or the other two test secrets. The test now supplies a stable conversation alias and keeps the complete original redaction assertion. The full rerun on the final code is reported above.
- Local evidence files are .local/phase5-before.xml, .local/phase5-before.json, .local/phase5-suite-final.xml and .local/phase5-coverage-final.json. The private test cluster stopped after the run.

### Financial regression

- The original synchronization tests exercise 100 approval submissions and 100 direct financial requests on each backend. Their database assertions check unique decisions and effects, receipt identity and financial state. These are service-level concurrency probes. Sustained HTTP throughput was not measured.
- With a $150 payment, $20 receives explicit confirmation. Another $15 needs support. The following $70 requires a manager. Support is denied on that final step. The test inspects three refund rows, three settlement events and a $105 payment counter.
- In the overlapping $60 and $50 case, the second proposal requires a manager. The earlier support grant fails revalidation before any debit. Rejected, cancelled and expired requests do not raise the tier. Confirmed mode counts approved grants before they settle.
- A suspended reviewer, a role change and requester disablement during a pause each leave no effect. A simulated crash after commit followed by reviewer disablement reconciles the prior $79.99 receipt once. Two authenticated staff competing for a decision yield one winner.

### Offline comparison

The 21-case router dry run validated labels without a model call. The preserved 45-case paired workflow dataset passed 31/33 original strict cases and all 12 approval cases per mode, with no observed duplicate or unauthorized effect. Case 5 repeats eligibility and case 7 adds a product lookup. These two strict mismatches remain. Local p50 / p95 were 619.322 / 2374.821 ms single and 227.664 / 2187.866 ms multi in the final offline run. Treat timing as descriptive. The harness uses controlled fixtures. No live-model quality, speed advantage or cost is inferred. [JSON](../eval/results/phase5_offline.json) and [CSV](../eval/results/phase5_offline.csv).

## Defects found and compatibility changes

- A legacy request-log assertion expected one record. Login generates a second record. The test now checks both events while preserving the original privacy and failure assertions.
- The reviewer page could leave a detached reason field after submitting a decision. Clearing the form container before rerun fixed the stale field. Sign-out could also leave the previous role selector in the UI tree. Navigation now renders only after the logout branch. The account-switch test checks both cleared state and successful sign-in as a different role.
- The original UI stub targeted the directly imported orchestrator. It now replaces the API entry point so the regression checks the same displayed message and token count through HTTP. The original metrics assertion runs as manager because operational metrics are manager-only. Support approval remains covered separately.
- Synthetic HTTP role changes in older tests were replaced by real session changes. Missing bearer credentials now produce 401. Existing denial, recovery, ownership, precision, concurrency and receipt assertions remain in the suite.
- Initial test probes attempted to edit an immutable expiry and assumed a credential-bearing prompt would be parsed as a clean refund instruction. Advancing the approval clock and separating the sensitive input from a subsequent explicit request preserve the production protections and exercise the intended evidence.

## Engineering rubric

The [original rubric](CURRENT_SYSTEM_AUDIT.md) awards 0–2 for each of five checks per category at demo scope. Scores are engineering judgments. No credit is added for more tests alone.

| Category | Phase 4 | Phase 5 | Checks | Evidence |
|---|---:|---:|---|---|
| Architecture | 9 | 9 | 2+2+2+2+1 | Shared service layer, legacy composition remains |
| Agent intelligence | 8 | 8 | 2+2+1+2+1 | Same deterministic workflow outcomes |
| Backend | 8 | 8 | 2+2+1+2+1 | Typed routes, legacy paths and open-ended input still present |
| Persistence | 10 | 10 | 2+2+2+2+2 | Additive migration and transactional state |
| Reliability | 8 | 8 | 1+2+1+2+2 | Prior recovery preserved. Live retries and fallback remain partial |
| Security | 5 | 8 | 2+2+2+1+1 | Authentication gains two points for verified credentials, token validation and revocation. Owner enforcement gains one for live tenant checks and negative cross-user tests. Redaction and abuse controls remain partial |
| Evaluation | 7 | 7 | 2+2+2+1+0 | Same provisional labels and no comparative CI gate |
| Observability | 7 | 8 | 2+2+1+1+2 | Durable action audit gains one point for correlated sign-in, denial, role edits, approvals, financial effects and resume failures with separate read permissions. Token and span coverage remains partial |
| Scalability | 5 | 5 | 1+2+1+0+1 | No distributed admission or sustained load measurement |
| Deployment | 6 | 6 | 2+2+1+0+1 | Local verification only |
| Total | 73 | 77 | | No production certification |

## Scope and readiness

| Classification | Capabilities |
|---|---|
| Implemented and verified | Local login, membership role checks, password changes, revocation, rotation, authentication controls, tenant-filtered reads and writes, tool permission checks, authenticated approval, cumulative exposure, receipt recovery, SQL migration, dashboards, security history and offline regression |
| Implemented but unverified | Existing live-provider adapters against real models, deployment-specific behavior outside the tested local environment |
| Partially implemented | Pattern-based privacy filtering, local throttling, staff onboarding and lifecycle, manual investigation and operational monitoring |
| Blocked | Shared production use pending independent security review, secure transport, key operations, retention and recovery procedures |
| Deferred | MFA, account recovery, external messaging, real payments, retrieval integration, MCP, gateway, React, distributed workers and cloud deployment |

Local Phase 6 development can build on these contracts with isolated data. Keep the permission matrix, negative tenant probes and one-effect financial tests as regression gates. Production and live-model quality remain unverified. Phase 6 has not started.

## File inventory

### Created (20)

- [docs/AUTHENTICATION.md](../docs/AUTHENTICATION.md)
- [docs/AUTHORIZATION_MATRIX.md](../docs/AUTHORIZATION_MATRIX.md)
- [docs/PHASE_5_IMPLEMENTATION_REPORT.md](../docs/PHASE_5_IMPLEMENTATION_REPORT.md)
- [docs/SECURITY_ARCHITECTURE.md](../docs/SECURITY_ARCHITECTURE.md)
- [docs/SESSION_MANAGEMENT.md](../docs/SESSION_MANAGEMENT.md)
- [docs/THREAT_MODEL.md](../docs/THREAT_MODEL.md)
- [eval/results/phase5_offline.csv](../eval/results/phase5_offline.csv)
- [eval/results/phase5_offline.json](../eval/results/phase5_offline.json)
- [migrations/versions/0004_identity.py](../migrations/versions/0004_identity.py)
- [src/auth_api.py](../src/auth_api.py)
- [src/backend/bootstrap.py](../src/backend/bootstrap.py)
- [src/http_controls.py](../src/http_controls.py)
- [src/operations_api.py](../src/operations_api.py)
- [src/services/security.py](../src/services/security.py)
- [src/ui_client.py](../src/ui_client.py)
- [tests/integration/test_authenticated_refunds.py](../tests/integration/test_authenticated_refunds.py)
- [tests/integration/test_authentication.py](../tests/integration/test_authentication.py)
- [tests/integration/test_authorization.py](../tests/integration/test_authorization.py)
- [tests/integration/test_identity_migration.py](../tests/integration/test_identity_migration.py)
- [tests/regression/test_identity_ui.py](../tests/regression/test_identity_ui.py)

### Modified (44)

- [.env.example](../.env.example)
- [README.md](../README.md)
- [api.py](../api.py)
- [app.py](../app.py)
- [constraints.txt](../constraints.txt)
- [docs/AGENT_EVALUATION.md](../docs/AGENT_EVALUATION.md)
- [docs/APPROVAL_API.md](../docs/APPROVAL_API.md)
- [docs/APPROVAL_RECOVERY.md](../docs/APPROVAL_RECOVERY.md)
- [docs/APPROVAL_STATE_MACHINE.md](../docs/APPROVAL_STATE_MACHINE.md)
- [docs/CONVERSATION_MEMORY.md](../docs/CONVERSATION_MEMORY.md)
- [docs/DATABASE_ARCHITECTURE.md](../docs/DATABASE_ARCHITECTURE.md)
- [docs/DEMO_SCENARIOS.md](../docs/DEMO_SCENARIOS.md)
- [docs/FEATURE_MATRIX.md](../docs/FEATURE_MATRIX.md)
- [docs/HUMAN_IN_THE_LOOP.md](../docs/HUMAN_IN_THE_LOOP.md)
- [docs/IMPLEMENTATION_ROADMAP.md](../docs/IMPLEMENTATION_ROADMAP.md)
- [docs/LOCAL_DEVELOPMENT_SETUP.md](../docs/LOCAL_DEVELOPMENT_SETUP.md)
- [docs/MULTI_AGENT_ARCHITECTURE.md](../docs/MULTI_AGENT_ARCHITECTURE.md)
- [docs/REFUND_TRANSACTION_DESIGN.md](../docs/REFUND_TRANSACTION_DESIGN.md)
- [docs/WORKFLOW_RECOVERY.md](../docs/WORKFLOW_RECOVERY.md)
- [eval/workflows.py](../eval/workflows.py)
- [requirements.txt](../requirements.txt)
- [src/approval_api.py](../src/approval_api.py)
- [src/approval_dashboard.py](../src/approval_dashboard.py)
- [src/core/config.py](../src/core/config.py)
- [src/database/engine.py](../src/database/engine.py)
- [src/database/models.py](../src/database/models.py)
- [src/database/repositories.py](../src/database/repositories.py)
- [src/services/approval_policy.py](../src/services/approval_policy.py)
- [src/services/approvals.py](../src/services/approvals.py)
- [src/services/chat.py](../src/services/chat.py)
- [src/services/commerce.py](../src/services/commerce.py)
- [src/services/refund_service.py](../src/services/refund_service.py)
- [src/tools.py](../src/tools.py)
- [src/workflows/graph.py](../src/workflows/graph.py)
- [src/workflows/specialists.py](../src/workflows/specialists.py)
- [src/workflows/storage.py](../src/workflows/storage.py)
- [tests/conftest.py](../tests/conftest.py)
- [tests/integration/test_approval_api.py](../tests/integration/test_approval_api.py)
- [tests/integration/test_http.py](../tests/integration/test_http.py)
- [tests/regression/test_approval_dashboard.py](../tests/regression/test_approval_dashboard.py)
- [tests/regression/test_apps.py](../tests/regression/test_apps.py)
- [tests/test_api.py](../tests/test_api.py)
- [tests/unit/test_contracts.py](../tests/unit/test_contracts.py)
- [tests/unit/test_supervisor.py](../tests/unit/test_supervisor.py)

Ignored local scratch databases, PostgreSQL test files, temporary dependency wheels, coverage data, test caches and report exports are outside this source inventory. The earlier phase reports, user environment files and upstream attribution are preserved.
