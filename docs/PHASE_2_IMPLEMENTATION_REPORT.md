# ResolveAI | Phase 2 implementation report

**17 December 2026 · Local synthetic development · 59/100.** The original two-writer defect was reproduced and corrected. On PostgreSQL 17.2 and SQLite, 100 full-refund contenders produced one committed effect. The graph still files pending requests. The separate explicit mock endpoint supports full and partial settlements without a model, reviewer or external payment provider. Shared use remains unsafe until authentication and authorization are implemented.

[Windows commands](LOCAL_DEVELOPMENT_SETUP.md) · [Database architecture and ERD](DATABASE_ARCHITECTURE.md) · [Transaction diagram and example](REFUND_TRANSACTION_DESIGN.md) · [Original baseline](BASELINE_EVALUATION.md) · [Original rubric](CURRENT_SYSTEM_AUDIT.md)

## Results and verification

| Metric | Phase 1 | Phase 2 | Verification status |
|---|---|---|---|
| Total tests | 38 | 98 | Collected and run |
| Passed | 38 | 98 | Includes original 38 |
| Failed | 0 | 0 | Final run |
| Skipped | 0 | 0 | Includes 20 PostgreSQL cases |
| Coverage | 75.2% approximate bytecode line reach | 88.52% statements, 68.14% branches, 85.33% combined | Different methods. No direct improvement percentage inferred |
| Dependency compatibility | Shared interpreter, broken requirements | Local Python 3.12.5, pip check clean | Verified on this Windows installation |
| Database compatibility | SQLite | Native PostgreSQL 17.2 and SQLite | Real engines, migration round trips and schema comparison |
| Concurrent refund | Two successes for one pending row | One effect under 100 full-refund contenders | Verified through stored state |
| Idempotency | None | Persisted keys, fingerprint, receipt, conflict and rollback | Both backends |
| Tenant isolation | Missing | Tenant/owner-scoped reads and writes with composite FKs | Verified for synthetic identities. Login deferred |
| FastAPI | Health 200 | Health, readiness, OpenAPI and ticket list 200 | Loopback HTTP plus API tests |
| Streamlit | Startup passed | Startup and scripted turn passed | Streamlit AppTest |
| Routing | 21 labels, no independent score | 21 labels dry-run valid | Real-model quality unmeasured |
| Maturity | 40/100 | 59/100 | Same rubric, engineering judgment |

**Final execution.** The full pytest run used a disposable PostgreSQL cluster under the project, a unique schema per PostgreSQL case and isolated SQLite fixtures. It finished in 98.37 seconds with one upstream Starlette TestClient warning about the deprecated AnyIO BlockingPortal alias. No dependency conflicts remained. The test distribution was 38 existing, 16 new unit, 34 new integration, 6 concurrency and 4 regression cases. Twenty PostgreSQL cases are included within these counts. Without the dedicated PostgreSQL test URL those 20 cases skip.

Coverage.py via pytest-cov recorded 972/1,098 statements and 139/204 branches in `src`, `api.py` and `app.py`. The combined figure is 1,111/1,302. Tests, migrations, evaluation and screenshot scripts are excluded. The report is available locally in ignored `.local/coverage.json`. Coverage of the model wrapper remains low. Both provider adapter imports succeeded offline. No LLM invocation, paid API call or delivery to an external service was used for validation.

- `pip check` and the installed-set constraints dry run passed. The 95-line Windows snapshot pins direct and transitive versions. Removed the unused legacy Google SDK and broad LangChain umbrella dependency. Core plus provider adapters support the current imports. The resolved LangGraph SDK is 0.3.15. The prior shared installation was not modified.
- Alembic empty upgrade, schema comparison, disposable downgrade and re-upgrade passed. Explicit seed repeat left changed records intact. SQLite fallback uses a distinct filename. A read-only snapshot fixture verified migration refusal and data preservation. No user database was imported.
- Ruff lint and formatting checks passed across 47 Python files. The 21-case evaluation dry run passed. Docker Compose rendered with local temporary credentials. Docker engine unavailable, so no container build or Docker-backed test was claimed. The local PostgreSQL binaries supplied the real server. It was stopped after testing. No service configuration changed.
- Uvicorn ran on an ephemeral loopback port against a fresh, migrated SQLite smoke store. Health, readiness, OpenAPI and scoped ticket listing returned 200. Two identical mock HTTP commands returned the same receipt. Streamlit AppTest verified a synthetic turn and token display. Scripted model responses exercised the real LangGraph and tool path.

### Concurrency evidence

Each case used a barrier and independent sessions. Threads wait for the bounded pool when all connections are busy. Inspect the [assertions](../tests/concurrency/test_refunds.py) for exact database checks. These are correctness experiments, not a capacity benchmark.

| Scenario on each backend | Observed outcome |
|---|---|
| 100 simultaneous full requests, same key | 100 successful responses referencing one refund ID, one 79.99 effect |
| 100 simultaneous full requests, different keys | One successful response, 99 business refusals, one 79.99 effect |
| Eight competing partial requests of 45.00 against 79.99 | One debit of 45.00, 34.99 remaining, seven refusals |
| Committed retry after engine disposal | Same stored result across three new attempts. Changed payload rejected |
| Injected failure during audit insert | Refund, balance update, audit and key rolled back. Retry succeeded |
| Other tenant or customer | Reads and writes refused. Same order references in separate tenants remained independent |
| Exact decimal boundary | 0.01 plus remaining 79.98 exhausted 79.99. Excess and subsequent full refund denied |

All three contention cases per engine checked one refund row, one matching audit event, one committed key and the expected payment counter and status. The test release point is application entry. Each PostgreSQL engine admits at most 16 simultaneous connections. No distributed replica or processor guarantee is implied.

### Timing samples

Five warmups followed by 100 sequential timed calls, logging disabled, perf-counter wall time and nearest-rank percentiles. The Phase 2 store contained the default 500 orders. Other workloads were running. Samples are descriptive and do not establish speedups, production capacity or model latency.

| Operation | Phase 1 P50 / P95 ms | Phase 2 P50 / P95 ms |
|---|---:|---:|
| Warm TestClient health | 1.820 / 6.024 | 1.703 / 7.780 |
| Direct order 1001 lookup on file SQLite | 4.845 / 14.029 | 1.416 / 7.952 |

## Defects and fixes

| Observed problem | Change and evidence |
|---|---|
| Original two-caller assertion returned 2 successes instead of 1 | Added regression before replacing legacy writes. Both originally returned refund ID 1. The first red run used the venv interpreter with read-only access to the existing pytest libraries during dependency installation. Final verification used only the isolated venv. Locking, constraints and atomic command now pass |
| Fixed-state payment exclusions allowed failed payments | Require pending, active order and a supported mock method. Test failed-state refusal |
| Import-time seeding and merges rewrote state | Explicit migrations and empty-only seed, retained legacy file, verified repeat behavior |
| Float money, generated ID collisions and unscoped joins | Decimal storage, database IDs, scoped unique keys and constrained ownership links |
| Customer names and raw errors could reach traces or logs | Safe public errors, trace field filtering, removed message and exception logging, masked inputs and scoped chat context |
| Failed lookup polluted last order | Ignore trace entries carrying an error |
| PostgreSQL initial integration run returned local offset instead of UTC | Normalize aware results to UTC and attach UTC to naive SQLite values. Kept the failing assertion and verified both engines |

## Feature disposition

| Status | Features and evidence boundary |
|---|---|
| **Implemented and verified** | Project-local venv, dependency checks, SQLAlchemy engines and transactions, nine business entities, Alembic, scoped queries, deterministic synthetic fixtures, full and partial mock refunds, persistent replay, audit rollback, safe API errors, structured logging, original graph adapters, health and UI smoke |
| **Implemented but unverified** | Linux container build, hosted CI workflow and dev container. Staging importer tested with a disposable SQLite snapshot only, no actual historical dataset or PostgreSQL staging import |
| **Partially implemented** | Server-configured demo identity and scope, ticket listing, selective text masking, limited public FAQ caching and successful write audit. No authenticated actors, full ticket lifecycle, comprehensive PII controls, denial audit or immutable audit storage |
| **Blocked** | Docker runtime verification because the local engine pipe was unavailable. Native PostgreSQL verification succeeded independently |
| **Deferred** | Persistent graph state, complete supervisor redesign, approval interrupts, JWT/RBAC, role dashboard, TrustRAG, MCP, Redis, workers, LiteLLM, real-model grading and deployment. Real financial processing is excluded |

## Maturity reassessment

Each row follows the five checks in the [original audit](CURRENT_SYSTEM_AUDIT.md) in the same order. Each check earns 0 for missing, 1 for partial and 2 for implemented at demo scope. No points are awarded for proposed code.

| Dimension | Before | Now | Checks | Evidence and deductions |
|---|---:|---:|---|---|
| Architecture | 6 | 9 | 2+2+2+2+1 | Shared graph and loop retained. Shared turn handler and service boundary added. Compatibility engine hook and global graph remain |
| Agent intelligence | 5 | 5 | 2+2+1+0+0 | Existing routes and tools. Substring router remains. No planner or completion verifier |
| Backend engineering | 6 | 8 | 2+2+1+2+1 | Typed APIs, synthetic operations and sanitized errors. Chat content validation limited and only some commands versioned |
| Data persistence | 4 | 8 | 2+2+2+0+2 | Real stores, migrations, fixed-point money and tested balance checks. No durable conversations |
| Reliability | 3 | 5 | 1+1+1+2+0 | Idempotent transactions added. Whole-graph retry, batch guard and quota fallback still partial. No workflow crash recovery |
| Security | 1 | 3 | 1+0+1+1+0 | Trusted synthetic owner checks and log minimization. No login, per-role tool policy, complete PII detection or abuse control |
| Evaluation | 5 | 5 | 2+2+1+0+0 | Stronger tests within existing unit-suite credit. Language dataset still narrow. No scored end-to-end model outcomes or comparative gate |
| Observability | 4 | 6 | 2+1+1+1+1 | Request correlation and committed write audit. Timing misses independent tool spans, tokens incomplete, no full linked traces or denial audit |
| Scalability | 2 | 4 | 1+2+0+0+1 | Pools and indexed owner lookups. Narrow cache, process-local state, no admission control and limited concurrency evidence |
| Deployment readiness | 4 | 6 | 2+2+1+0+1 | Existing UI image definition and CI retained. Constraints verified on Windows only, full stack untested, migration instructions without a complete restore/release rehearsal |
| **Total** | **40** | **59** | | Local development assessment. No production certification |

## Change inventory

**24 existing source, configuration and documentation files changed.** Original tests kept their assertions. Changes to the original routing test, agent base loop and evaluation script were formatting only. The memory/error test also lost an unused import. The original seven audit documents and root license remain intact.

- [.devcontainer/devcontainer.json](../.devcontainer/devcontainer.json)
- [.dockerignore](../.dockerignore)
- [.env.example](../.env.example)
- [.github/workflows/ci.yml](../.github/workflows/ci.yml)
- [.gitignore](../.gitignore)
- [Dockerfile](../Dockerfile)
- [README.md](../README.md)
- [api.py](../api.py)
- [app.py](../app.py)
- [eval/run_eval.py](../eval/run_eval.py)
- [requirements.txt](../requirements.txt)
- [src/agents/base.py](../src/agents/base.py)
- [src/agents/faq_agent.py](../src/agents/faq_agent.py)
- [src/agents/order_agent.py](../src/agents/order_agent.py)
- [src/backend/db.py](../src/backend/db.py)
- [src/backend/seed.py](../src/backend/seed.py)
- [src/errors.py](../src/errors.py)
- [src/llm.py](../src/llm.py)
- [src/logging_config.py](../src/logging_config.py)
- [src/memory.py](../src/memory.py)
- [src/orchestrator.py](../src/orchestrator.py)
- [src/tools.py](../src/tools.py)
- [tests/test_memory_errors.py](../tests/test_memory_errors.py)
- [tests/test_routing.py](../tests/test_routing.py)

**30 project files added.** The generated local environment, test artifacts and database cluster are excluded from this source inventory.

- [alembic.ini](../alembic.ini)
- [compose.yaml](../compose.yaml)
- [constraints.txt](../constraints.txt)
- [docs/DATABASE_ARCHITECTURE.md](../docs/DATABASE_ARCHITECTURE.md)
- [docs/LOCAL_DEVELOPMENT_SETUP.md](../docs/LOCAL_DEVELOPMENT_SETUP.md)
- [docs/PHASE_2_IMPLEMENTATION_REPORT.md](../docs/PHASE_2_IMPLEMENTATION_REPORT.md)
- [docs/REFUND_TRANSACTION_DESIGN.md](../docs/REFUND_TRANSACTION_DESIGN.md)
- [migrations/env.py](../migrations/env.py)
- [migrations/script.py.mako](../migrations/script.py.mako)
- [migrations/versions/0001_core.py](../migrations/versions/0001_core.py)
- [pyproject.toml](../pyproject.toml)
- [requirements-dev.txt](../requirements-dev.txt)
- [src/backend/import_sqlite.py](../src/backend/import_sqlite.py)
- [src/core/config.py](../src/core/config.py)
- [src/core/exceptions.py](../src/core/exceptions.py)
- [src/database/engine.py](../src/database/engine.py)
- [src/database/models.py](../src/database/models.py)
- [src/database/repositories.py](../src/database/repositories.py)
- [src/schemas/refund.py](../src/schemas/refund.py)
- [src/services/chat.py](../src/services/chat.py)
- [src/services/commerce.py](../src/services/commerce.py)
- [src/services/refund_service.py](../src/services/refund_service.py)
- [tests/concurrency/test_refunds.py](../tests/concurrency/test_refunds.py)
- [tests/conftest.py](../tests/conftest.py)
- [tests/integration/test_http.py](../tests/integration/test_http.py)
- [tests/integration/test_storage.py](../tests/integration/test_storage.py)
- [tests/regression/test_apps.py](../tests/regression/test_apps.py)
- [tests/regression/test_refund_race.py](../tests/regression/test_refund_race.py)
- [tests/unit/test_contracts.py](../tests/unit/test_contracts.py)
- [tests/unit/test_import_sqlite.py](../tests/unit/test_import_sqlite.py)

Ignored local outputs include `.venv/`, `.local/` with test databases, the stopped test cluster, its local credential, dependency cache and verification files, pytest/Ruff caches, bytecode and `.coverage`. Treat the entire local scratch directory as private. Nothing was staged, committed, pushed or deployed.

## Phase 3 readiness

**Ready for local Phase 3 development with synthetic data.** Versioned schema, tenant scope and repeatable transaction tests provide the storage foundation. The next design must bind durable conversation threads to trusted identities, separate business commits from checkpoint replay and prevent graph retries from implying financial authorization. Keep the explicit mock endpoint private. Authentication, rate limits, real identity boundaries and end-to-end recovery evidence are required before shared use. No Phase 3 implementation was started.
