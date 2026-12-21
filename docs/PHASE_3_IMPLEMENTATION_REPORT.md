# ResolveAI | Phase 3 implementation report

**18 December 2026 · Local synthetic development only**

## Executive summary

The application now coordinates multi-intent support requests, remembers conversations across restarts and resumes interrupted graph execution against the original database. Server-side services still control ownership, balances and synthetic writes. PostgreSQL 17.2 and file SQLite were exercised directly. Offline comparisons measure the scheduler, rules and fixtures. Real-model performance remains unverified. This demo shares one configured identity and is unsuitable for production or shared access.

[Architecture and diagrams](MULTI_AGENT_ARCHITECTURE.md) · [Conversation example](CONVERSATION_MEMORY.md) · [Failure handling and resume](WORKFLOW_RECOVERY.md) · [Evaluation and individual misses](AGENT_EVALUATION.md) · [Windows commands](LOCAL_DEVELOPMENT_SETUP.md) · [Preserved Phase 2 report](PHASE_2_IMPLEMENTATION_REPORT.md)

## Validation

Before editing the graph, the existing 98 tests passed in 30.28 seconds. The baseline coverage file `.local/phase3-before.json` confirms 972/1098 statements and 139/204 branches. Both runs use the same pytest-cov branch settings in `pyproject.toml`, measuring the application including `src`, `api.py` and `app.py` while excluding scripts, evaluations, tests and migrations.

| Metric | Phase 2 | Phase 3 | Verification status |
|---|---|---|---|
| Automated tests | 98 passed | 168 passed, including 36 PostgreSQL | Verified with local pytest |
| Failed / skipped | 0 / 0 | 0 / 0 | Final combined run |
| Statement coverage | 88.52% | 90.72% | 1956/2156 |
| Branch coverage | 68.14% | 79.37% | 454/572 |
| Combined coverage | 85.33% | 88.34% | 2410/2728 |
| Persistent conversation memory | Process-local | SQL history, metadata and pending references | Restart and ownership tests on both engines |
| Checkpoint recovery | None | Synchronous SQL saver, lease and receipts | Injected failures before saved checkpoints |
| Multi-intent execution | One route | Validated plans and dependencies | Offline fixtures and integration tests |
| Parallel execution | No scheduled fan-out | Independent read waves | Two-worker rendezvous test |
| Agent handoffs | One selected role | Named specialists and persistent tickets | Verified role changes and ticket replay |
| Provider compatibility | Original Groq and Gemini | Offline, Groq and Ollama, retained legacy path | Offline and mocked HTTP verified. Live unverified |
| Workflow safety | Basic retry and repetition guard | Persistent attempt budgets, allowlist and absolute deadline | Recovery, invalid model output and retry tests |
| Refund correctness | One effect under 100 contenders | Same contention protection plus committed-receipt recovery | Stored state on both databases |
| Evaluation | 21 route labels | 33 paired cases including 21 original prompts | 31/33 strict passes per mode. Provisional offline only |
| Agent intelligence | 5/10 | 8/10 | Engineering rubric |
| Overall maturity | 59/100 | 71/100 | Engineering rubric |

The final run took 354.16 seconds and produced `.local/phase3-suite.xml` and `.local/phase3-coverage.json`. All ten workflow package files are included. The existing Starlette TestClient deprecation warning concerns the AnyIO BlockingPortal alias. An earlier run timed out during Streamlit startup. The unchanged 60-second test passed in isolation and then in 7.96 seconds in the final suite. No timeout or prior assertion was relaxed.

The dependency check, Ruff lint and format checks for 61 Python files, legacy dataset dry run, migration round trips, schema comparison, API liveness/readiness and Streamlit tests passed. On a separate freshly migrated SQLite store, FastAPI TestClient returned 200 for health, readiness, OpenAPI, tickets and a multi-order chat. Streamlit AppTest verified a real offline graph turn and trace. The isolated native PostgreSQL cluster stopped after verification. Under each database, 100 concurrent requests sharing a key returned one receipt. With 100 different keys there was one success. Competing partial refunds also stayed within the captured amount. These tests assert persisted records and balances. They do not measure production throughput.

For exact [Windows startup, migration, full PostgreSQL test and evaluation commands](LOCAL_DEVELOPMENT_SETUP.md), use the project-local interpreter and a separate synthetic development store. The PostgreSQL test URL is for disposable schemas only.

## Changes and evidence

- The shared runtime claims a conversation and persists filtered input. A typed LangGraph supervisor validates tasks, resolves references, schedules independent reads, joins indexed results and verifies task coverage before delivering a response. Only registered handlers run. The serial baseline uses the same protective checks.
- A checkpoint adapter on the existing SQLAlchemy engine stores complete synchronous LangGraph steps. Scoped workflow rows preserve attempts and deadlines. Fault injection covers committed effects before checkpoint save. Identical replay returns the stored receipt even after the deadline. No replay operation accepts a model-selected principal.
- Migration `0002` adds four tables, a scoped ticket owner constraint and a unique ticket workflow reference. Old business records remain the authority for financial state. No existing user database was upgraded during validation.
- The support UI displays workflow status, tool activity, token usage, retries and timing. HTTP adds scoped session history, workflow inspection, request lookup and resume. The original low-level agent APIs remain available for compatibility. No global interpreter, Git metadata, credentials or upstream licenses were changed.
- The Groq and local Ollama adapters accept validated tool calls or structured responses. Offline tests replace transport. The existing locked checkpoint version became an explicit dependency. No new provider SDK, paid call, deployment or external telemetry was needed.

### Defects found and addressed

| Finding | Correction |
|---|---|
| Process-only context vanished on restart | Persist owner-scoped messages, references and pending tasks. Dispose engines and re-open the same stores in tests |
| Independent reads could lose or reorder output | Indexed reducer and barrier-based concurrency test. Verify both order IDs and response order |
| Lost checkpoint after a successful refund | Reuse a server-derived workflow key and validated receipt. Assert exactly one refund, audit, idempotency row and correct balance |
| Handoff retries could duplicate tickets | Unique workflow reference with a transactional lookup and replay test |
| Existing UI test exposed a missing messages field | Reconstruct the browser message view from stored history. Retain the original assertion |
| “I paid but never got my order” favored payment status | Check non-delivery wording before generic payment terms |
| An ambiguous “Check 1009” opened a ticket | Ask what operation to perform |
| Malformed amounts could match a numeric substring | Parse the complete amount, ask about conflicts and reject malformed decimals before creating a proposal |
| Synthetic payment replay could lose the original outcome | Record the capture receipt with the payment audit and verify recovery after deadline expiry |
| An evaluation denial flag was attached to the missing-ID case | Move it to the out-of-scope order case. Keep strict plan mismatches visible |

## Maturity reassessment

Five checks per dimension, scored 0 absent, 1 partial and 2 implemented at demo scope. Check order follows the [original audit](CURRENT_SYSTEM_AUDIT.md). These scores are engineering judgments. No live-model points are inferred.

| Dimension | Phase 2 | Phase 3 | Checks | Evidence and deductions |
|---|---:|---:|---|---|
| Architecture | 9 | 9 | 2+2+2+2+1 | Shared graph, worker and service boundaries. Legacy global graph and context adapter remain |
| Agent intelligence | 5 | 8 | 2+2+1+2+1 | Dependency planning adds two points. Evidence-derived responses add one. Classification is rule-heavy and semantic verification limited |
| Backend engineering | 8 | 8 | 2+2+1+2+1 | More versioned inspection endpoints. Partial input validation and legacy commands remain |
| Data persistence | 8 | 10 | 2+2+2+2+2 | Two points for migrated conversation history, owner-scoped recovery and restart tests on both engines |
| Reliability | 5 | 7 | 1+2+1+2+1 | Duplicate and cycle checks plus durable counters improve the repetition guard. Fault injection verifies scoped recovery. No automated failover or live retry evidence |
| Security | 3 | 4 | 1+0+1+1+1 | Workflow caps add limited abuse protection. No login, role authorization, comprehensive PII controls or per-client rate limiting |
| Evaluation | 5 | 7 | 2+2+2+1+0 | Additional categories include multi-intent, retry, follow-up, denial and replay. Outcome checks include database effects. Provisional labels and no comparative CI gate |
| Observability | 6 | 7 | 2+2+1+1+1 | Timed worker events and workflow latency add one. Token reporting and linked spans remain incomplete |
| Scalability | 4 | 5 | 1+2+1+0+1 | Shared database replaces process-only application memory. Limited concurrency tests, no distributed admission control or capacity evidence |
| Deployment readiness | 6 | 6 | 2+2+1+0+1 | Windows development verified. No release rehearsal, full-stack CI or container run |
| **Total** | **59** | **71** | | Synthetic local scope only |

## Capability status and remaining work

| Status | Capabilities |
|---|---|
| Implemented and verified | Scoped persistence and history limits, typed plans, read fan-out, sequential dependencies, role selection, ambiguity handling, ticket persistence, synthetic refund safety, checkpoint and request replay, bounded retries, offline providers, API/UI smoke, serial comparison and exports |
| Implemented but unverified | Live Groq and Ollama behavior, model quality, real token consumption, hosted CI and container runtime |
| Partially implemented | Language coverage, reference resolution, deterministic claim checks, duplicate-payment investigation, rejection explanations, privacy filtering, interruption recovery, timing and correlation. No hard preemption of synchronous calls or background recovery. See the architecture and recovery documents |
| Blocked | Credible real-model accuracy and price estimates lack a live benchmark, independently reviewed labels and verified pricing. No paid calls were authorized |
| Deferred | Full authentication, approval UI, TrustRAG, MCP, React, Redis, workers, LiteLLM gateway, real payment integration and deployment |

## File inventory

**New files**

- `src/workflows/__init__.py`, `types.py`, `graph.py`, `planner.py`, `providers.py`, `specialists.py`, `verification.py`, `runtime.py`, `storage.py` and `checkpoint.py` in the same package
- `migrations/versions/0002_workflows.py`
- `tests/unit/test_supervisor.py` and `tests/integration/test_workflows.py`
- `eval/workflows.py`, `eval/workflow_cases.json`, `eval/results/phase3_offline.json` and `eval/results/phase3_offline.csv`
- `docs/PHASE_3_IMPLEMENTATION_REPORT.md`, `docs/MULTI_AGENT_ARCHITECTURE.md`, `docs/CONVERSATION_MEMORY.md`, `docs/WORKFLOW_RECOVERY.md` and `docs/AGENT_EVALUATION.md`

**Updated files**

- `api.py`, `app.py`, `src/orchestrator.py`, `src/services/chat.py` and `src/services/commerce.py`
- `src/core/exceptions.py`, `src/database/engine.py`, `src/database/models.py` and `migrations/env.py`
- `tests/conftest.py`, `requirements.txt` and `.env.example`
- `README.md`, `docs/LOCAL_DEVELOPMENT_SETUP.md`, `docs/FEATURE_MATRIX.md` and `docs/IMPLEMENTATION_ROADMAP.md`

Generated caches, test stores, process logs, JUnit and coverage reports under the project are local verification artifacts. Keep `.local` private.

## Example interactions on fresh fixtures

| Customer | Verified behavior |
|---|---|
| Where is order 1001 and what is the refund status of order 1002? | Reports 1001 delivered and no refund recorded for 1002 |
| My headphones arrived damaged. Check whether I am eligible for a refund and explain the return policy. | Uses order 1001, checks up to 79.99 USD and cites the 30-day policy. No refund is opened |
| I was charged twice for my order. Check my payment history and raise a support ticket if necessary. | Asks for an order. After 1001, reports one payment record, explains the second charge cannot be confirmed and opens a high-priority review ticket |
| Cancel my order and refund my payment. | Requests an order if needed. Checks cancellation and payment before refund eligibility and raises review. No cancellation or settlement |

## Phase 4 readiness

Ready for the next **local, synthetic** development phase. Keep the graph and database contracts under regression tests. Independently review evaluation labels, investigate remaining strict misses, verify any opted-in provider separately and test harder crash and retention scenarios before broader use. Real customer access requires authenticated principals and stronger data controls. Phase 4 has not started.
