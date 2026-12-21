# Phase 7 · Gateway and observability

Implemented after the [Phase 8 dashboard](PHASE_8_IMPLEMENTATION_REPORT.md). The new [gateway](LLM_GATEWAY.md) and [manager metrics](OBSERVABILITY.md) retain the offline default. See [startup commands](FRONTEND_SETUP.md) and [demo with API inventory](REACT_DASHBOARD.md).

## Changes

| Area | Files |
|---|---|
| Model selection and admission | New src/workflows/gateway.py. Updated inference.py, providers.py, planner.py and the isolated fault adapter in eval/experiment.py |
| Persistent observations | New src/workflows/telemetry.py. Updated storage.py and src/dashboard_api.py. Existing workflow JSON, no schema migration or backfill |
| React monitoring | New frontend/src/pages/Inference.tsx and ui/Timeline.tsx. Updated Analytics.tsx, Library.tsx, Assistant.tsx, App.tsx, api.ts, types.ts, styles.css and vite.config.ts |
| Verification | New tests/unit/test_gateway.py. Updated tests/integration/test_dashboard.py, frontend/src/app.test.tsx and frontend/tests/dashboard.spec.ts |
| Developer experience | Updated scripts/dashboard.ps1, README, progress, setup, dashboard documentation and implementation roadmap |

## Findings

The legacy adapter and structured planner now both account for attempts. The structured gateway supports capability and budget checks, configurable complexity routing and explicit alternate targets. Both live adapters retain their fixed network endpoints. Shared per-process cooldowns prevent immediate repeated requests after a positive Retry-After. Durable counters still constrain retries. Business permissions, command grammar, approval checks and reconciliation remain in the application.

Manager Analytics and Agent Activity show observed routing, provider volume and health, token totals, transport latency percentiles, error rate, retries, fallbacks, estimated USD and frequently attempted authorized tools. The inspector includes per-call details. Offline activity displays no live requests and unknown usage. There is no benchmark feed.

## Verification

- Deterministic tests covered structured failover, invalid responses, throttle cooldown, half-open recovery, pricing, unknown usage, privacy and manager visibility. Real provider quality and latency remain unverified.
- Chrome passed the final expanded browser journey with 22 [screenshots](screenshots/). [Mobile review](screenshots/approval-mobile.png) and [mobile analytics](screenshots/analytics-mobile.png) cover the integrated build. A table display conflict initially widened the mobile approval page. The scroll wrapper now has explicit block sizing. The final browser console and HTTP error lists were empty.
- The persisted order 1001 proof counted one approval, one refund, one audit event and one idempotency record for USD 79.99. The customer saw the receipt after reload. Manager metrics and audit history reflected the transaction. Administrative navigation excluded approvals.
- Type checking, ESLint, seven React unit tests and Vite production build passed. Route splitting reduced the entry bundle from approximately 736 KB to 461 KB minified. Rollup removed two unreadable comment annotations from Zod. A Vitest process took too long to exit during a parallel run. A single thread worker completed cleanly.
- Python dependency validation passed. Ruff lint and format checks passed on 17 changed Python files. Windows PowerShell parsed the startup script. Interactive passphrase enrollment remains a manual operator action.

## Compared with Phase 6

| Metric | Phase 6 | Integrated Phase 8 and Phase 7 |
|---|---:|---:|
| Python tests collected | 408 | 422 |
| Complete invocation | 408 passed | 421 passed, 1 failed, 0 skipped |
| Latest outcome by unique test after focused repair | 408 passed | 422 passed across two invocations |
| Native PostgreSQL | 104 passed | 107 passed |
| Concurrency | 22 passed | 22 passed |
| Statement coverage | 89.78% | 89.56% (5,069/5,660) |
| Branch coverage | 78.05% | 77.69% (1,327/1,708) |
| Combined coverage | 87.06% | 86.81% |
| Engineering maturity | 78/100 | 78/100 |

The initial run was interrupted and produced no report. The completed replacement run took 1,155.81 seconds. All database, concurrency, MCP integration, financial, authentication and Streamlit regression cases passed. One pre-existing Starlette/AnyIO deprecation warning remains. The isolated PostgreSQL server shut down cleanly.

**Repair and retest.** Offline admission returned before the fault-injection adapter could emit its simulated timeout. The gateway now routes offline requests only to their offline adapter and isolates injected circuits. No live alternate can be selected from offline mode. The focused rerun passed all 116 selected tests, including the unchanged failing assertion. Three PostgreSQL variants in that subset were excluded from the rerun after passing in the complete run. Matching JUnit class and test names gives 422 distinct passing outcomes. There was no second complete run after the fix. Coverage above comes from the completed full invocation before this correction.

Local evidence files are .local/p87-final.xml, .local/p87-final.json and .local/p87-retest.xml. The frontend tests and browser scenario are separate from the Python counts. No new model benchmark was run.

## Scope and assessment

| Capability | Classification |
|---|---|
| React, session restoration, four roles, approval handoff, manager analytics, tool catalog, scoped telemetry and gateway failure handling | Implemented and verified locally |
| Live Ollama and Groq adapter behavior, actual price accuracy and upstream TrustRAG | Implemented but unverified against live services |
| Provider health and inference retention | Partially implemented. Passive observations, per-process breakers and workflow-level persistence. No distributed health or accounting guarantee during a crash |
| Local live smoke | Blocked. No running Ollama process was observed |
| Optional LiteLLM integration, hosted calls, large model comparisons, Phase 9, deployment | Deferred |

Retain **78/100** under the [Phase 6 rubric](PHASE_6_IMPLEMENTATION_REPORT.md). Architecture 9, agent intelligence 8, backend 8, persistence 10, reliability 8, security 8, evaluation 8, observability 8, scalability 5 and deployment 6. Local evidence improves visibility and usability. Independent quality validation, capacity measurements, distributed monitoring, browser security review and deployment assurance remain outstanding.

**Phase 9** can proceed with isolated approved diagnostics using the regression results above. Keep benchmark reporting separate, freeze reviewed comparison inputs and preserve the reserved evaluation split. No production readiness claim.
