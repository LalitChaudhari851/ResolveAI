# Phase 4 implementation report

**ResolveAI · 18 December 2026 · Local synthetic scope**

## Executive summary

A refund request can now survive a process restart and wait for the right person. The durable LangGraph interrupt holds no worker. SQL decides which actor can grant or refuse an immutable proposal. On resume the service checks the decision against fresh, locked business facts before recording a synthetic effect. Receipt reconciliation handles a lost checkpoint after the financial commit.

[PowerShell demonstrations](DEMO_SCENARIOS.md) · [Human review design](HUMAN_IN_THE_LOOP.md) · [Approval state machine](APPROVAL_STATE_MACHINE.md) · [Recovery](APPROVAL_RECOVERY.md) · [REST API](APPROVAL_API.md) · [Evaluation](AGENT_EVALUATION.md) · [Phase 3 baseline](PHASE_3_IMPLEMENTATION_REPORT.md)

## Verification

Before editing application code the full Phase 3 suite passed in 83.82 seconds with the existing project-local Python 3.12.5 environment. The measured baseline matched the prior report. The native PostgreSQL 17.2 cluster under the project and isolated file SQLite stores were used. Each PostgreSQL test received its own schema. The test server was stopped after each combined run.

| Metric | Phase 3 | Phase 4 | Verification |
|---|---|---|---|
| Automated tests | 168 | 252 | 84 additional cases including the missing amount regression |
| Passed / failed / skipped | 168 / 0 / 0 | 252 / 0 / 0 | Combined run in 256.93 seconds |
| PostgreSQL cases | 36 | 70 | Actual native PostgreSQL 17.2 |
| Statement coverage | 90.72% | 91.44% | 2640/2887 |
| Branch coverage | 79.37% | 80.35% | 646/804 |
| Combined coverage | 88.34% | 89.03% | 3286/3691 |
| Human review | Pending refund only | Durable interrupt, decision and resume | Real LangGraph with database state |
| Approval persistence | None | Requests, decisions and event history | Both engines and a separate process restart check |
| Crash recovery | Workflow and payment receipts | Approval creation, grant, claim, settlement and completion | Fault injection and lease takeover |
| Concurrent approvals | None | One decision and one effect under 100 contenders | Database assertions on both engines |
| Financial correctness | Locked and idempotent | Same protections plus decision binding and fresh validation | Existing races and new stale-balance tests |
| Offline evaluation per mode | 31/33 strict | 31/33 original, 43/45 expanded, 45/45 business checks | Provisional deterministic labels |
| FastAPI and dashboard | Chat and traces | Review API plus separate Streamlit customer and reviewer views | TestClient and AppTest |
| Engineering maturity | 71/100 | 73/100 | Same engineering rubric |

Both modes passed all 12 additional scenarios including the support review path, customer confirmation, denial, expiry, cancellation, stale state and replay. Manager thresholds are tested separately in the automated suite. The original 8 multi-task cases still pass. The two original strict mismatches remain. Scenario 5 repeated an eligibility check already included in return handling. Scenario 7 added a useful product lookup for reported damage. Both satisfy the observed business checks. Each mode recorded 0 forbidden tool events, 0 observed duplicate or unauthorized effects in the applicable probes, and 0 model tokens. The [paired evaluation guide](AGENT_EVALUATION.md) gives denominators, limitations and timing. These results do not estimate live model accuracy or cost.

Coverage uses the unchanged branch-enabled pytest-cov settings covering application source, API and UI. The baseline and final machine-readable outputs are `.local/phase4-before.json`, `.local/phase4-before.xml`, `.local/phase4-coverage.json` and `.local/phase4-suite.xml`. The suite reports one upstream Starlette TestClient warning about AnyIO's deprecated BlockingPortal alias. Dependency validation, Ruff lint and formatting, and the original 21-case dry run passed. The installed LangGraph 1.0.10 and checkpoint 4.4.1 supported synchronous interrupt and resume with the existing saver. No package change was needed.

## Engineering changes

- Revision 0003 adds approval requests, decisions and a versioned event log. The tests migrate both engines from 0002 with an existing synthetic tenant, customer and conversation and verify preservation. An empty database round trip and model comparison are also exercised. Existing user databases were left alone.
- The refund specialist issues a proposal. The graph persists the verified plan, interrupts and later loads a server-authorized decision. A confirmation is valid only at the customer tier. No client-supplied resume value is used for authorization. The conversation remains usable while the proposal is waiting.
- A single service owns the status transitions, proposal fingerprint, role validation, expiration, review claim and settlement checks. The Phase 2 transaction primitive is reused inside the final authorization transaction. The API and Streamlit share the same decision and query services.
- Customer and reviewer windows use distinct configuration. The decision dashboard shows paged results, reviewed evidence, history, amount, progress, outcomes, receipts and persisted metrics. The application sends no off-platform notification.
- The paired runner separates task outcome from strict tool matching. It retains prior results and adds independent stateful review and denial experiments. Live-model benchmarking was deferred.

### Safety-related compatibility changes

The former mock HTTP command created a financial effect immediately. It now returns a workflow response with review status, then a receipt on completed replay. The corresponding HTTP regression checks zero settlement before approval plus original-key replay, payload conflict and one completed refund afterward. The proposal crash test now checks one proposal and one request event, no payment debit and no financial receipt until review. The independent sandbox settlement and legacy pending-service tests still inspect actual financial rows, audit and idempotency state. TestClient and AppTest fixtures supply explicit loopback settings to exercise the local guard. No previous safety assertion was relaxed to permit duplicate effects.

### Defects discovered during verification

- A completion update attempted to flush the receipt ID before the execution timestamp and status. The database rejected that intermediate state. Loading the timestamp before mutating the row keeps the final update consistent.
- A missing amount in a partial request could yield an eligibility response without a clarification. The supervisor now asks for a complete amount and order reference. No proposal is created.
- The initial expiry test advanced the decision clock but left the queue sweep on real time. Both now use the same approval clock for due selection and transition tests.
- AppTest needed an explicit loopback server address to exercise demo mode. The test configuration matches the documented CLI binding.

## Concurrency and recovery evidence

| Experiment on each database | Observed business result |
|---|---|
| 100 synchronized identical approval submissions | All returned the same grant state. One decision and one grant event. After resume, one completed refund of 79.99 USD, one payment decrement of refundable balance, one financial audit and one receipt |
| Support approval versus manager rejection, owner cancellation or a competing manager grant | Exactly one valid decision and one transition from pending. Conflicting commands refused |
| Approval versus expiry | The expired clock resulted in one expiry event, no grant and no financial effect |
| Ten concurrent resume attempts | One receipt ID across successful returns and one financial effect. Competing active claims may conflict |
| Four simultaneous equal proposals | One active proposal and no settlement |
| Partial grants of 45.00 and 50.00 against 79.99 | One completed and one revalidation failure. The single recorded amount equals the payment counter |
| Unauthorized customer, foreign tenant or wrong owner | Decision denied or resource hidden. No authorization acquired |
| Stale balance | An independent 49.99 refund left 30.00 of 79.99. The prior 70.00 grant failed revalidation. No substituted or additional refund |
| Changed policy, order, amount or decision role | Revalidation failed before a new business effect |
| Original Phase 2 refund races | Same-key and different-key 100-contender protections and partial refund limits still pass |

The 100-submission cases took 2.745 seconds on SQLite and 3.537 seconds on PostgreSQL including test setup and teardown as reported in JUnit XML. Contenders synchronize at application entry and create independent sessions. The PostgreSQL pool permits up to 16 concurrent checked-out connections per engine. These are correctness tests, with no throughput or production capacity claim.

Fault injection covered proposal creation before the next checkpoint, interrupted waiting, a committed decision before resume, the execution claim before settlement, the financial commit before approval completion and approval completion before the terminal graph save. Connection disposal and replay checked ledger state. A separate test abandoned a running claim, expired its lease, recovered and rejected the stale worker. Receipt recovery also passed with an expired approval clock.

A separate SQLite smoke test used three independent Python processes on a new migrated and seeded store. The first entered waiting state. The second retrieved the pending proposal and replayed its grant. The third retrieved the original 79.99 USD receipt and verified the customer conversation. Health, readiness and OpenAPI returned 200 in all three via TestClient. AppTest covered startup, rejection validation, reviewer approval, completed history and explicit customer confirmation. No real processor, browser load test or external notification was involved.

## Capability disposition

| Status | Scope |
|---|---|
| Implemented and verified | Scoped SQL approval state, deterministic USD policy, support and manager boundaries, confirmation, rejection, cancellation, expiration, real interrupt and resume, receipt recovery, migration preservation, conflicts and races, API validation, dashboard interactions and paired offline evaluation |
| Implemented but unverified | Live provider adapters, hosted CI and container runtime. No live quality or cost claims |
| Partially implemented | Identity simulation, heuristic investigation, text masking, synchronous timeout handling and operational recovery. Explicit expiry sweep and manual reconciliation are required. No scheduler or external delivery |
| Blocked | Shared or production access lacks authenticated authorization and operational controls. No such access was enabled |
| Deferred | Phase 5 authentication and production roles, external payment processing, full retrieval platform, MCP, React, Redis, Celery, gateway and cloud deployment |

Review amounts are classified per request. There is no time-window aggregation across separately approved partial refunds. Direct SQL administration is trusted. ORM guards protect normal writes but cannot stop a privileged database user. A reviewer process shares a single synthetic role among its local clients. Existing legacy reservations are not automatically converted. Conversation output is refreshed on reload. The tests establish one local business effect under the tested transaction and failure conditions, without a distributed or external processor guarantee.

## Maturity

The [original scoring rubric](CURRENT_SYSTEM_AUDIT.md) awards 0, 1 or 2 per check at demo scope. These are engineering judgments.

| Dimension | Phase 3 | Phase 4 | Checks in original order | Justification |
|---|---:|---:|---|---|
| Architecture | 9 | 9 | 2+2+2+2+1 | Shared services and graph. Legacy composition remains |
| Agent intelligence | 8 | 8 | 2+2+1+2+1 | Planning and deterministic verification retained. Human authorization adds no evidence of model intelligence |
| Backend engineering | 8 | 8 | 2+2+1+2+1 | Typed review contracts, incomplete validation of open-ended text, legacy commands |
| Data persistence | 10 | 10 | 2+2+2+2+2 | Migrated business and workflow stores already earned demo credit |
| Reliability | 7 | 8 | 1+2+1+2+2 | Recovery now covers pre- and post-commit failures, an abandoned claim, fencing, durable interrupt and separate processes. Retry and fallback remain partial |
| Security | 4 | 5 | 2+0+1+1+1 | Scoped role checks, separation of duties and a guarded refund path improve action permissions at demo scope. Authentication remains absent |
| Evaluation | 7 | 7 | 2+2+2+1+0 | More outcome dimensions. Labels remain provisional with no comparative CI gate |
| Observability | 7 | 7 | 2+2+1+1+1 | Durable approval histories improve inspection. No full denial audit, comprehensive spans or reliable live token data |
| Scalability | 5 | 5 | 1+2+1+0+1 | Database concurrency checks and released waiting workers. No distributed load or admission test |
| Deployment readiness | 6 | 6 | 2+2+1+0+1 | Local Windows validation only. No release or restore rehearsal |
| **Total** | **71** | **73** | | Local synthetic development only |

## File inventory

**21 new files**

- [docs/APPROVAL_API.md](../docs/APPROVAL_API.md)
- [docs/APPROVAL_RECOVERY.md](../docs/APPROVAL_RECOVERY.md)
- [docs/APPROVAL_STATE_MACHINE.md](../docs/APPROVAL_STATE_MACHINE.md)
- [docs/DEMO_SCENARIOS.md](../docs/DEMO_SCENARIOS.md)
- [docs/HUMAN_IN_THE_LOOP.md](../docs/HUMAN_IN_THE_LOOP.md)
- [docs/PHASE_4_IMPLEMENTATION_REPORT.md](../docs/PHASE_4_IMPLEMENTATION_REPORT.md)
- [eval/approval_cases.json](../eval/approval_cases.json)
- [eval/approval_scenarios.py](../eval/approval_scenarios.py)
- [eval/results/phase4_offline.csv](../eval/results/phase4_offline.csv)
- [eval/results/phase4_offline.json](../eval/results/phase4_offline.json)
- [migrations/versions/0003_approvals.py](../migrations/versions/0003_approvals.py)
- [src/approval_api.py](../src/approval_api.py)
- [src/approval_dashboard.py](../src/approval_dashboard.py)
- [src/services/approval_policy.py](../src/services/approval_policy.py)
- [src/services/approval_queries.py](../src/services/approval_queries.py)
- [src/services/approvals.py](../src/services/approvals.py)
- [tests/concurrency/test_approval_races.py](../tests/concurrency/test_approval_races.py)
- [tests/integration/test_approval_api.py](../tests/integration/test_approval_api.py)
- [tests/integration/test_approvals.py](../tests/integration/test_approvals.py)
- [tests/regression/test_approval_dashboard.py](../tests/regression/test_approval_dashboard.py)
- [tests/unit/test_approval_policy.py](../tests/unit/test_approval_policy.py)

**30 modified files**

- [.env.example](../.env.example)
- [README.md](../README.md)
- [api.py](../api.py)
- [app.py](../app.py)
- [docs/AGENT_EVALUATION.md](../docs/AGENT_EVALUATION.md)
- [docs/CONVERSATION_MEMORY.md](../docs/CONVERSATION_MEMORY.md)
- [docs/DATABASE_ARCHITECTURE.md](../docs/DATABASE_ARCHITECTURE.md)
- [docs/FEATURE_MATRIX.md](../docs/FEATURE_MATRIX.md)
- [docs/IMPLEMENTATION_ROADMAP.md](../docs/IMPLEMENTATION_ROADMAP.md)
- [docs/LOCAL_DEVELOPMENT_SETUP.md](../docs/LOCAL_DEVELOPMENT_SETUP.md)
- [docs/MULTI_AGENT_ARCHITECTURE.md](../docs/MULTI_AGENT_ARCHITECTURE.md)
- [docs/REFUND_TRANSACTION_DESIGN.md](../docs/REFUND_TRANSACTION_DESIGN.md)
- [docs/WORKFLOW_RECOVERY.md](../docs/WORKFLOW_RECOVERY.md)
- [eval/workflows.py](../eval/workflows.py)
- [src/database/engine.py](../src/database/engine.py)
- [src/database/models.py](../src/database/models.py)
- [src/services/refund_service.py](../src/services/refund_service.py)
- [src/workflows/graph.py](../src/workflows/graph.py)
- [src/workflows/planner.py](../src/workflows/planner.py)
- [src/workflows/runtime.py](../src/workflows/runtime.py)
- [src/workflows/specialists.py](../src/workflows/specialists.py)
- [src/workflows/storage.py](../src/workflows/storage.py)
- [src/workflows/types.py](../src/workflows/types.py)
- [src/workflows/verification.py](../src/workflows/verification.py)
- [tests/conftest.py](../tests/conftest.py)
- [tests/integration/test_http.py](../tests/integration/test_http.py)
- [tests/integration/test_workflows.py](../tests/integration/test_workflows.py)
- [tests/test_api.py](../tests/test_api.py)
- [tests/unit/test_contracts.py](../tests/unit/test_contracts.py)
- [tests/unit/test_supervisor.py](../tests/unit/test_supervisor.py)

Ignored local artifacts include scratch databases, test reports, caches and native cluster logs. No parent project, Git metadata, credential file, global installation or upstream license was modified.

## Phase 5 readiness

Ready for local identity and authorization work. Bind authenticated actors to the existing server-side decision boundary, validate real reviewer separation, control data access, and define retention and reconciliation ownership before any shared use. Phase 5 was not started.
