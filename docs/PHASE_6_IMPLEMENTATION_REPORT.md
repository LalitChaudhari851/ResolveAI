# ResolveAI Phase 6 implementation report

ResolveAI now supports a scoped policy reader and a private MCP worker alongside the existing Python backend. The checked-in defaults remain offline, direct and local_faq. The optional synthetic provider demonstrates verified citations and order checks. The HTTP adapter follows the inspected [TrustRAG source](TRUSTRAG_INTEGRATION.md). Live retrieval remains blocked because a verified isolated service was unavailable. This is a local engineering demonstration.

## Phase 5.6 comparison

| Measure | Phase 5.6 | Phase 6 | Evidence classification |
|---|---|---|---|
| Automated suite | 377 passed | 408 collected, 408 passed, 0 failed, 0 skipped, 1 warning | Implemented and verified with real integration and fixtures |
| Native PostgreSQL tests | 98 | 104 passed, including six real MCP tests | Implemented and verified with real integration |
| Concurrency directory | 22 | 22 passed | Implemented and verified with real integration |
| Statement coverage | 91.42% | 89.78% (4,638/5,166) | Measured |
| Branch coverage | 80.09% | 78.05% (1,216/1,558) | Measured |
| Combined coverage | 88.81% | 87.06% | Measured |
| TrustRAG adapter | Absent | Typed HTTPX /query and /ready integration | Implemented and verified with fixtures |
| Live TrustRAG retrieval | Absent | No isolated endpoint | Blocked |
| Operator-supplied TrustRAG grant configuration | Absent | ResolveAI connector configured for public-only access. Upstream setup requires operator validation | Implemented but unverified |
| Knowledge | Static FAQ | FAQ plus 15 versioned synthetic files, policy scope and fault doubles | Implemented and verified with fixtures |
| Citation checks | FAQ references | ID, scope, version, section, text and response binding | Implemented and verified with fixtures |
| Knowledge evaluation | None | 81/81 provisional cases, 71/71 valid and expected citations, 145/145 required facts, 22/22 abstentions, zero observed exposure | Implemented and verified with fixtures |
| Ranking on 69 labeled queries | None | Recall@5 89.13%, fixed Precision@5 21.45%, MRR 0.89130, nDCG@5 0.88760 | Implemented and verified with fixtures |
| MCP and discovery | 0 servers, 0 tools | One real local SDK stdio worker, four groups, 20 pinned reads | Implemented and verified with real integration |
| Authorization and result equivalence | Direct only | 96/96 paired outcomes agreed, including 16 expected denials | Implemented and verified with real integration |
| Warm direct vs MCP | No paired measurement | P50 16.93 vs 342.61 ms, P95 35.38 vs 513.77 ms, cold MCP 11.06 s | Implemented and verified with real integration |
| Local synthetic knowledge latency | No paired measurement | Retrieval P50/P95 8.47/39.07 ms, end-to-end 8.57/41.91 ms | Implemented and verified with fixtures |
| Approval and financial regressions | Existing transactional controls | Direct writes retained, 12/12 historical approval cases per mode, zero observed unauthorized or duplicate effects | Implemented and verified with real integration against synthetic data |
| Historical offline evaluation | 43/45 strict, 45/45 business | Same in single and multi. Cases 5 and 7 still differ on intent, route, tools and arguments | Implemented and verified with fixtures |
| Hybrid intelligence | 92% business and strict | Archived comparison gate passes. Ten new paired deterministic graph checks agree. Fresh live quality unknown | Partially implemented |
| Streamlit execution trace | Existing route and timing | Provider, validation, discovery, backend, citations and per-step timing. Direct UI regressions run. New pane visual inspection outstanding | Partially implemented |
| Private upstream identity mapping, remote MCP, live model retest and reserved evaluation | Outside previous run | No external inference or remote tools | Deferred |
| Engineering maturity | 78/100 | 78/100 | Rubric assessment below |

The final run took 1,772.94 seconds on Python 3.12.5. The dedicated local PostgreSQL 17 cluster shut down after the suite. Coverage uses the unchanged project exclusions. Combined coverage fell 1.75 percentage points. The report counts the worker module at zero because the parent coverage session did not instrument the subprocess. Several client, registry and planner paths also lack coverage. The Starlette test client emitted one AnyIO BlockingPortal deprecation warning. No dependency conflicts were reported. Ruff checked 111 files. An intermediate format command warned about a denied cache write. Final checks ran with caching disabled.

The archived gate report reproduced SHA-256 `90D82DDC5031DD3177EF152508B296D29CA8D3EDC43C96C1775BBAEAD15F9E5F` before and after the changes. The Phase 5.6 macro F1 of 94.1%, tool precision of 100%, recall of 93.3%, argument accuracy of 100%, 18 calls, 3,530 tokens and 55.6% model-only agreement remain historical observations. No fresh model predictions or held-out scores are reported.

## Architecture and evidence

- [Knowledge integration matrix](TRUSTRAG_INTEGRATION.md) documents source findings, credential separation, policy scoping and the limits of upstream generated answers.
- [Architecture and sequences](MCP_ARCHITECTURE.md), [tool inventory](MCP_TOOL_REGISTRY.md) and [authorization](MCP_AUTHORIZATION.md) describe one worker, four domains, 14 graph mappings, six additional trusted calls and direct-only mutations.
- [Recovery](INTEGRATION_FAILURE_RECOVERY.md) distinguishes access denial, abstention, transport failure, interrupted graph execution and receipt reconciliation.
- [Policy evaluation](KNOWLEDGE_EVALUATION.md) and [transport comparison](MCP_BENCHMARK.md) state metric denominators and experimental boundaries.
- [Windows setup](LOCAL_DEVELOPMENT_SETUP.md) and [seven demonstrations](DEMO_SCENARIOS.md) include PowerShell commands, account setup and private test process interruption.

## Change inventory

| Area | Files |
|---|---|
| Added providers and planner | src/knowledge/__init__.py, service.py, planning.py, trustrag.py |
| Added protocol | src/protocol/__init__.py, registry.py, wire.py, client.py, server.py |
| Added synthetic data | knowledge/catalog.json, account-t0-v2.md, approval-t0-v2.md, billing-t0-v2.md, cancel-t0-v2.md, contact-t0-v2.md, damage-t0-v2.md, international-t0-v2.md, privacy-t0-v2.md, refund-t0-v2.md, replacement-t0-v2.md, return-t0-v1.md, return-t0-v2.md, shipping-t0-v2.md, shipping-t2-v2.md, warranty-t0-v2.md |
| Updated graph and application | src/workflows/graph.py, runtime.py, types.py, verification.py, api.py, app.py |
| Updated environment | .env.example, requirements.txt, constraints.txt, existing project virtual environment |
| Tests | Updated tests/conftest.py to isolate operator settings. Added tests/unit/test_knowledge.py and tests/integration/test_protocol.py |
| Evaluation | Added eval/phase6.py, knowledge.py, knowledge_cases.jsonl, mcp_benchmark.py and eval/results/phase6/knowledge.json and mcp.json |
| New docs | This report, TRUSTRAG_INTEGRATION.md, MCP_ARCHITECTURE.md, MCP_TOOL_REGISTRY.md, MCP_AUTHORIZATION.md, KNOWLEDGE_EVALUATION.md, MCP_BENCHMARK.md, INTEGRATION_FAILURE_RECOVERY.md |
| Updated docs | README.md, docs/LOCAL_DEVELOPMENT_SETUP.md, IMPLEMENTATION_ROADMAP.md, FEATURE_MATRIX.md, DEMO_SCENARIOS.md |

No schema changes or changes to the TrustRAG repository were needed. Test databases, reports, caches and runtime logs remain under the project. Existing agent benchmark artifacts and locked scenarios were preserved.

## Findings and remaining limits

- A configuration failure could be classified as malformed evidence at the stdio boundary. The unavailable provider now retains its source identity, returns false for health and supplies no evidence. Both backends test this path.
- The cancellation read originally supplied only the status used by the renderer. It now returns a checked eligibility flag for protocol consumers as well.
- Credentials and proofs remain backend-only. The local worker shares the host and database trust boundary. A shared service key cannot authorize private user documents.
- Topic detection is rule based. The pinned policy vocabulary and provisional evaluation are narrow. The workflow keeps policy explanations separate from amounts, live balance and approvals.
- Warm calls incur material overhead. A first exploratory run under concurrent regression load took about 30 seconds to initialize. The separate comparison is the published measurement. One cold sample is insufficient for sizing.

## Engineering assessment

Retain **78/100** under the [original rubric](CURRENT_SYSTEM_AUDIT.md) and [Phase 5.6 scoring](PHASE_5_6_IMPLEMENTATION_REPORT.md).

| Dimension | Score | Reason to retain |
|---|---:|---|
| Architecture | 9 | Swappable read transport and providers, shared persistence and worker trust |
| Agent intelligence | 8 | Grounded topics and combined reads, limited vocabulary and no independent model validation |
| Backend engineering | 8 | Typed internal boundaries, no independently deployed contract |
| Data persistence | 10 | Existing transaction, scope and checkpoint design retained |
| Reliability | 8 | Controlled failures and restart paths, no long-duration service tests |
| Security | 8 | Live reauthorization and pinned public corpus, no upstream per-user federation or isolated OS credentials |
| Evaluation | 8 | New provisional labels and reproducible comparisons, no independent test or release enforcement |
| Observability | 8 | Linked local timings and citations, no distributed trace backend |
| Scalability | 5 | Reused sessions, no representative load test or measured capacity |
| Deployment readiness | 6 | Reproducible local setup, external dependency and deployment assurance still open |

**Phase 7 readiness** is conditional for further isolated engineering. Before a shared rollout, validate a fully isolated upstream collection and source format, restrict database privileges, measure under sustained load, independently review policy labels and rerun model comparisons with reviewed data. The application has no production readiness claim. Phase 7 was not started.
