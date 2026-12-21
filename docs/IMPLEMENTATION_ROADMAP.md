# ResolveAI | Implementation roadmap

## Current sequence

Phase 6 → [8 · React dashboard](PHASE_8_IMPLEMENTATION_REPORT.md) → [7 · gateway and observability](PHASE_7_IMPLEMENTATION_REPORT.md) → 9 · evaluation. The React workspace shipped locally before gateway integration. Keep Streamlit until parity is established. The next evaluation work requires approved diagnostics, independent label review, measured load and explicit permission before any hosted run. Historical estimates below remain for context.

## Phase 6 local implementation

The [integration report](PHASE_6_IMPLEMENTATION_REPORT.md) supersedes earlier planning notes. Local MCP and scoped synthetic policies are opt-in. Keep the direct fallback configuration operator-selected. Require isolated upstream integration evidence, independent label review, stress measurements and a service credential deployment review before considering wider use.


## Status after Phase 5.6

[Hybrid routing and comparative gates](PHASE_5_6_IMPLEMENTATION_REPORT.md) are opt-in. Independently review the provisional labels and freeze the candidate before a reserved release. See the [gate instructions](REGRESSION_GATE.md). 

## Status after Phase 5.5

[Local evaluation](PHASE_5_5_IMPLEMENTATION_REPORT.md) adds opt-in model supervision and paired evidence. Keep the deterministic application default. Review provisional labels, improve proposal reliability, then test with a frozen configuration before using evaluation results as a release gate. 

## Status after Phase 5

[Authenticated local access](AUTHENTICATION.md) replaces process-defined customer and reviewer accounts. The [report](PHASE_5_IMPLEMENTATION_REPORT.md) covers migration, active grant checks, cumulative policy, isolation, session handling and recovery. Further local development should preserve these boundaries. Address the [remaining risks](THREAT_MODEL.md) before shared use. 

## Historical status after Phase 4

[Human review](HUMAN_IN_THE_LOOP.md) and [recovery](APPROVAL_RECOVERY.md) now support synthetic local refund decisions. The stored workflow and approval records support explicit reconciliation. No background notification outbox or worker was added. See the [implementation report](PHASE_4_IMPLEMENTATION_REPORT.md) for measured results. Phase 5 authentication remains pending.

## Historical status after Phase 3

[Phase 2](PHASE_2_IMPLEMENTATION_REPORT.md) delivered scoped synthetic transactions. [Phase 3](PHASE_3_IMPLEMENTATION_REPORT.md) delivers durable graph execution, persistent conversation context, controlled handoffs and a paired evaluation harness. Remaining checks include real-provider quality, independent scenario review and broader recovery testing. Phase 4 is pending. Continue to use only isolated synthetic data.

## Original Phase 1 roadmap

**Phase 1 ends with documentation.** All paths and commands for subsequent phases are proposals. No implementation, credential changes, commits, publishing or deployment are included.

## Delivery decision

| Milestone | Incremental person-days | Cumulative after Phase 1 | Proof |
|---|---:|---:|---|
| Private synthetic demo, phases 2–4 | 11–17 | 11–17 | Customer requests full refund, manager decides, restart and replay yield one mock receipt |
| Authenticated MVP, add phase 5 | 4–6 | 15–23 | Real local sign-in and role separation with durable audit |
| Portfolio build, core of phases 6–10 | 19–31 | 34–54 | Grounded policy, gateway, React, benchmark and reproducible local stack |
| Advanced extensions, if justified | 10–19 | 44–73 | TrustRAG/MCP, routed models, shared cache, workers and larger performance experiments |

Planning estimates for one developer with six focused hours per day. They include coding, local tests and documentation, exclude waiting for access, and assume synthetic data, full refunds only and no external financial provider. Phase 1 is budgeted separately at 1–2 person-days, not measured time. Full core is roughly 7–11 five-day weeks after planning. Keep delivery incremental. If time is short, stop after phase 5 and show the decision through Swagger. Do not wait for React or Redis to demonstrate correctness.

```mermaid
flowchart LR
    A[1 Audit] --> B[2 Storage and scope]
    B --> C[3 Durable conversation]
    C --> D[4 Approval and receipt]
    D --> E[5 Authenticated MVP]
    E --> F[6 Policy and tools]
    F --> G[7 Gateway and telemetry]
    G --> H[8 React]
    H --> I[9 Evaluation]
    I --> J[10 Reproducible release]
```

## 1 · Repository audit and architecture planning | 1–2 days

- **Objective and tasks.** Establish source provenance, offline baseline, risks, reference fit and target boundaries. Determine the smallest credible end-to-end proof.
- **Create** the seven files in `docs/` linked from [the audit](CURRENT_SYSTEM_AUDIT.md). **Modify** no pre-existing files. **Dependencies** existing Python and Git, pytest, local disposable storage, public source inspection.
- **Acceptance and tests.** Distinguish observed, upstream and proposed metrics. Verify file integrity, test counts, dry-run dataset and UI/API smoke. Record unavailable Docker engine and provider limitations.
- **Risk.** The local parent has no committed project history. Preserve current files and record the matching upstream revision. No staging or parent-repository changes.

## 2 · Backend restructuring and PostgreSQL | 4–6 days · essential

**Objective.** Replace implicit global database setup with a scoped service boundary and a repeatable migration. Start with one customer, one delivered order, one pending payment example and a second tenant reusing an order reference.

**Exact next work, in order**

1. In ResolveAI only, create a dedicated Python 3.12 virtual environment. Separate runtime and development dependencies. Resolve a clean compatible LangGraph/Core/SDK set and run `python -m pip check`, `python -m pytest -q` and `python eval/run_eval.py --dry-run` before changing behavior. Keep 3.11 CI coverage while compatible. If unsupported, document and test the change before updating CI or Docker.
2. Add characterized tests for order lookup, delivered eligibility, duplicate request refusal, missing order, payment pending-only, explicit seeding and import without DDL. Mark discovered defects with failing regression tests before fixes. Run against disposable databases.
3. Create validated settings, engine/session factories, a transaction context and a DB-only Compose service with persistent volume and readiness. Support native local PostgreSQL on Windows if Docker Desktop is unavailable. Keep SQLite selectable for existing tests. Remove initialization and engine swapping from import paths. Add an explicit local initialization entry point and update start instructions in the same change.
4. Define tenant, customer, order, payment, refund request and synthetic transaction mappings with fixed-point amounts, currency, constrained statuses, composite ownership references and active-request uniqueness. Generate and review Alembic revision 0001. Validate empty upgrade, downgrade on a disposable DB and re-upgrade. Use an explicit fixture principal injected server-side until phase 5.
5. Seed two synthetic tenants idempotently. For an existing SQLite file, use a read-only import dry run with explicit owner mapping, amount conversion via Decimal strings and reconciliation of counts, totals and statuses. Ignore placeholder refunds, preserve meaningful history and reject ambiguous mappings. Keep originals intact and support reverting the application to the original store before new writes.
6. Move lookup, eligibility and simulated payment mutation into services. Enforce paid/delivered/balance/owner rules and explicit pending checks. Use database-generated IDs and one transaction per command. Maintain compatibility wrappers for existing tools. Preserve request creation while preventing direct execution or legacy bypasses.
7. Verify on a clean test database with the following **future** commands. Prepare a local test-specific configuration first. Refuse integration tests against any shared database.

```powershell
docker compose up -d --wait postgres
python -m alembic upgrade head
python -m src.backend.seed
python -m pytest -q
python -m pytest -q tests/integration
python eval/run_eval.py --dry-run
```

**Create** `requirements-dev.txt`, tested lock files, `compose.yaml`, `alembic.ini`, `migrations/env.py`, `migrations/versions/0001_core.py`, `src/settings.py`, `src/backend/{session,repositories,import_sqlite}.py`, `src/domain/{money,refunds,permissions}.py`, `src/application/orders.py` and `tests/integration/test_storage.py`. **Modify** `requirements.txt`, `.env.example` names only, `.gitignore`, `.dockerignore`, `src/backend/{db,seed}.py`, `src/tools.py`, `api.py`, `app.py`, `tests/test_tools.py`, Dockerfile and README. **Dependencies** SQLAlchemy 2, psycopg 3 binary, Alembic, pydantic-settings and PostgreSQL.

**Exit gate.** Clean dependency check, original test behaviors preserved except documented safety corrections, repeat seed leaves changed rows intact, no import writes, cross-owner reads denied, concurrent requests cannot create two active requests. Reconcile seeded paid amounts by currency and record import exceptions. **Risks** ambiguous identity mappings, SQLite locking differences and startup breakage. Require a real PostgreSQL job before accepting the write path.

## 3 · Multi-agent orchestration and durable memory | 3–5 days · essential

- **Objective and tasks.** Add tickets, messages, runs and a PostgreSQL saver. Route a typed intent through existing specialist adapters. Persist verified order context, collect missing details, enforce total call/deadline limits, remove global FAQ result caching and persist escalation. Keep an offline scripted provider. Start with one actionable task and defer general decomposition until evaluated.
- **Create** `src/workflows/{state,graph,verify}.py`, `src/application/tickets.py`, `src/integrations/models.py`, `migrations/versions/0002_tickets.py`, `tests/integration/test_resume.py`. **Modify** `src/orchestrator.py`, `src/memory.py`, `src/agents/*.py`, `src/errors.py`, `api.py`, `app.py` and dependency locks. **Dependencies** compatible LangGraph, langgraph-checkpoint-postgres, psycopg pool, Pydantic v2.
- **Exit and tests.** Restart between “track 1002” and “refund it” and recover the correct order with a refusal. Failed lookups cannot change ownership. Verify unknown tool denial, history bounds, two-session isolation, expired run fencing and concurrent message sequence.
- **Risks** checkpoint schema changes, extra pools, duplicate turns. Version state and keep business facts authoritative. Depends on phase 2.

## 4 · Approval and reliable mock execution | 4–6 days · essential

- **Objective and tasks.** Persist active proposal and audit, interrupt separately, authorize decision, resume server thread, revalidate and post one mock receipt. Implement decision expiry, stored results, pending-resume recovery and a local outbox. Demo through FastAPI docs using distinct synthetic customer and reviewer test principals in an isolated local profile. No public access.
- **Create** `src/application/{approvals,refunds,recovery}.py`, `src/api/approvals.py`, `src/workflows/refund.py`, `src/backend/audit.py`, `migrations/versions/0003_approvals.py` and `tests/integration/test_refund_races.py`. **Modify** `api.py`, `src/tools.py`, `src/agents/refund_agent.py`, workflow graph, DB models and services. **Dependencies** phases 2–3, PostgreSQL constraints, LangGraph interrupt/resume, pytest.
- **Exit and tests.** Approve, reject, expire, change order before execution, race two reviewers and replay after a lost response. Inject failures before and after commit, before interrupt and before resume. Exactly one ledger row and one balance change for approved success, zero for every denial. Audit and receipt roll back together.
- **Risk** graph and application commits are separate. Reconcile by stable action and run identifiers. Recovery must not require an LLM call.

## 5 · Authentication, authorization and audit | 4–6 days · essential

- **Objective and tasks.** Replace local fixture identity with JWT login, memberships, explicit grants and role-scoped views. Harden confirmation, access checks and audit retention. Convert Streamlit to a compatibility client, mask traces, close legacy paths and expose staff queue and SLA state.
- **Create** `src/api/{auth,tickets,operations}.py`, `src/application/identity.py`, `src/backend/users.py`, `migrations/versions/0004_identity.py`, `tests/integration/test_isolation.py`. **Modify** `api.py`, `app.py`, permissions, repositories, tools, logging, configuration and locks. **Dependencies** PyJWT, Argon2 via pwdlib, FastAPI dependencies, phases 2–4.
- **Exit and tests.** Two-tenant API suite checks expired/wrong-audience tokens, self-approval, stale membership, resource enumeration, actor overrides, chat compatibility and PII-free logs. Complete the refund with separate authenticated sessions and a durable receipt.
- **Risks** stale role claims and test identity leakage. Fail startup in shared mode if a fixture provider is enabled.

## 6 · Policy, TrustRAG and MCP | original estimate 2–4 core days + 4–7 optional

**Current status.** The [Phase 6 report](PHASE_6_IMPLEMENTATION_REPORT.md) records the implemented paths under src/knowledge and src/protocol. A live isolated TrustRAG run remains blocked. The original planning notes below describe estimates and proposed filenames.

- **Objective and tasks.** Add versioned policy citations and evidence refusal, synthetic delivery investigation, cancellation/return/replacement request capture and transaction dispute triage. Verify TrustRAG’s actual scope, authentication and response contract before optional integration. Expose read-only order, payment and policy MCP catalogs only for another client.
- **Create** `src/domain/policy.py`, `src/integrations/policy.py`, `data/policies/`, `tests/test_evidence.py`, optional `src/integrations/{trustrag,mcp_servers}.py`. **Modify** `src/agents/{faq_agent,order_agent,payment_agent,refund_agent}.py`, `src/tools.py`, permissions, evidence verifier and settings. **Dependencies** phase 5, httpx, optional MCP SDK and TrustRAG endpoint.
- **Exit and tests.** Verify policy dates, citations, no-evidence escalation, prompt injection resistance, denied tool discovery and execution, contract mismatch and outage fallback. No unsupported return, cancellation or bank action claim.
- **Risk** external API and policy semantics unknown. Keep the local reader and deterministic eligibility independent.

## 7 · LLM gateway and observability | 3–5 core days + 3–6 optional

- **Objective and tasks.** Add Groq through LiteLLM, typed validation, budgets, redacted JSON spans, token accounting, pricing provenance and fault limits. Optional Ollama fallback, Langfuse export, Redis evidence caching and Celery dispatch only with demonstrated demand.
- **Create** `src/integrations/{gateway,telemetry}.py`, `src/application/budgets.py`, `tests/test_gateway.py`, optional `src/integrations/cache.py` and `src/jobs/notifications.py`. **Modify** `src/llm.py`, `src/logging_config.py`, `src/errors.py`, `src/agents/base.py`, settings, Compose and locks. **Dependencies** LiteLLM, optional langfuse, redis, celery and Ollama.
- **Exit and tests.** Inject quota, timeout, invalid schema, cache loss, unknown usage and open circuit. Verify bounded attempts, controlled fallback, correlated sanitized spans and cost arithmetic. Replay notifications without duplicate delivery.
- **Risks** SDK conflicts and sensitive telemetry. Run offline provider doubles in CI. No unapproved paid calls or unreviewed trace export.

## 8 · React customer interface and operations dashboard | 5–8 days

- **Objective and tasks.** Build responsive customer thread, citation cards, status and receipt, manager decision panel, queue filters, audit timeline and role-specific navigation. Keep Streamlit through parity.
- **Create** `frontend/package.json`, lock, `vite.config.ts`, `src/{main,Customer,Operations,Approval}.tsx`, API client, styles and browser tests under `frontend/`. **Modify** API schemas, `api.py`, `app.py`, Compose and README. **Dependencies** Node LTS, React, Vite, TypeScript, Tailwind CSS, TanStack Query, Vitest, Playwright and phase 5 contracts.
- **Exit and tests.** Two browser contexts complete a refund across reloads. Test keyboard, narrow screen, expired login, pending actions, double-click, stale decisions, errors and logout cache clearing.
- **Risks** leaked staff details and UI drift. Validate generated types against OpenAPI and enforce every permission on the server.

## 9 · Evaluation and optimization | 6–9 core days + 3–6 optional

- **Objective and tasks.** Materialize and independently review the [200 cases](TESTING_STRATEGY.md), implement single/fixed/routed comparison, regression gates and a synthetic HTTP load profile. Optimize only measured bottlenecks. Optional expanded datasets, adaptive calibration and soak runs.
- **Create** `eval/{scenarios.jsonl,runner.py,metrics.py,manifest.json}`, `tests/e2e/`, `tests/load/locustfile.py`. **Modify** `eval/run_eval.py`, tests, graph, gateway and CI. **Dependencies** pytest-cov, Locust, httpx, Playwright and phases 3–8 as applicable.
- **Exit and tests.** Freeze labeled splits, prove scoring against known failures, report case counts and uncertainty by variant, verify ledger and tenant invariants under contention. Keep live model results separate from fixtures.
- **Risks** benchmark leakage, limited reviewer availability and tiny safety slices. Reserve holdout, publish denominators and block release on any unauthorized effect.

## 10 · Docker, CI/CD and documentation | 3–5 days

- **Objective and tasks.** Build non-root API and web images, Compose profiles, one-shot migrations, checks, backup/restore rehearsal, Windows instructions, CI artifact reports and a manual release gate.
- **Create** `frontend/Dockerfile`, `docs/RUNBOOK.md`, `.github/workflows/release.yml` and smoke checks. **Modify** Dockerfile, Compose, `.dockerignore`, `.github/workflows/ci.yml`, README and configuration template. **Dependencies** Docker Compose, GitHub Actions, PostgreSQL service and release tooling. No automatic publishing.
- **Exit and tests.** Fresh startup with no provider key in offline mode. Verify readiness, migration and restore, restart without reseeding, UI/API smoke and clean logs. PR gates run unit, PostgreSQL, frontend and offline evaluation checks. Release only from an approved tested SHA.
- **Risks** secrets in build context, volume resets and divergent environments. Use explicit build inclusions, validate image contents, document rollback and keep all notices.

See the current sequence at the top of this document for implementation status.
