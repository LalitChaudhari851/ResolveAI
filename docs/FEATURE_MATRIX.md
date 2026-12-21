# ResolveAI | Feature matrix

## Phase 6 snapshot

| Capability | Status | Evidence |
|---|---|---|
| Private MCP server, discovery and controlled tool calls | Implemented and verified with real integration | [Architecture](MCP_ARCHITECTURE.md) and [registry](MCP_TOOL_REGISTRY.md) |
| Scoped synthetic policy retrieval and citation validation | Implemented and verified with fixtures | [Knowledge evaluation](KNOWLEDGE_EVALUATION.md) |
| TrustRAG HTTP adapter | Implemented and verified with fixtures | [Contract and limits](TRUSTRAG_INTEGRATION.md) |
| Live isolated TrustRAG | Blocked | No compatible local service verified |
| Private upstream knowledge and shared-host federation | Deferred | No delegated identity mapping |
| Hybrid on the new integration path | Partially implemented | Shared execution boundary, fresh model measurements outstanding |

## Phase 5 local snapshot

| Capability | Status | Scope |
|---|---|---|
| Password login, JWT and rotating refresh sessions | Implemented and verified | Local SQL persistence, immediate session revocation |
| Account and grant administration | Implemented and verified | Four roles, suspension, staff role changes and scoped security events |
| Customer and staff isolation | Implemented and verified | Server-bound case, owner, history, workflow and tool access |
| Financial approval and recovery | Implemented and verified | Authenticated reviewers, cumulative USD thresholds and receipt-first recovery |
| Browser application | Implemented and verified | One Streamlit process, independent session state and backend permissions |
| Live model behavior | Implemented but unverified | Existing provider adapters, offline checks only |
| Operational security | Partially implemented | Local limits, redaction and audit. No independent security review, managed key lifecycle or archival policy |
| Shared production deployment | Blocked | Private synthetic scope only |
| External payments, MFA, messaging and later roadmap | Deferred | Outside this phase |

[Phase 5 evidence](PHASE_5_IMPLEMENTATION_REPORT.md) and [permission matrix](AUTHORIZATION_MATRIX.md)

## Phase 4 local snapshot

| Capability | Status | Boundary |
|---|---|---|
| Customer confirmation, support and manager policy | Implemented and verified | Process-scoped synthetic roles, USD only |
| SQL proposal, decision, event history and durable interrupt | Implemented and verified | SQLite and PostgreSQL |
| Revalidation and receipt reconciliation | Implemented and verified | Synthetic transactions, injected failures and concurrent clients |
| Review API and Streamlit views | Implemented and verified | Local API contracts and scripted UI interactions |
| Live model quality and provider costs | Implemented adapters but unverified live | No live benchmark in this phase |
| Privacy, reviewer identity and investigation | Partially implemented | Pattern filtering, demo roles and manual review flags |
| Production access | Blocked | No authenticated authorization for shared environments |
| Full authentication, external payments and deployment | Deferred | Outside the local demo |

[Phase 4 evidence](PHASE_4_IMPLEMENTATION_REPORT.md)

## Phase 3 local snapshot

| Capability | Status | Evidence boundary |
|---|---|---|
| Phase 2 refunds and scoped SQL access | Implemented and verified | Synthetic transactions on both engines |
| Multi-intent graph, serial baseline and durable tickets | Implemented and verified | Shared handlers, dependency waves, bounded retries |
| Persistent chat and scoped checkpoints | Implemented and verified | Resume and committed refund tests |
| Provider tool calling | Implemented but unverified live | Mocked HTTP contracts for Groq and Ollama |
| Natural language, verification, privacy and recovery | Partially implemented | Rules, templates, selective masking and explicit recovery |
| Production identity, approval UI, gateway and deployment | Deferred | Outside this phase |

See the [current report](PHASE_3_IMPLEMENTATION_REPORT.md) for measurement and limitations.

## Historical Phase 1 snapshot

Snapshot of the [audited code](CURRENT_SYSTEM_AUDIT.md). **Implemented** means functional for the narrow demo scope. **Partial** indicates an incomplete workflow or enforcement gap. **Simulated** identifies synthetic behavior. **Missing** indicates no implementation found. **Mismatch** marks a documentation or UI claim that needs qualification. Phase numbers refer to the [roadmap](IMPLEMENTATION_ROADMAP.md).

| Capability | Current state and evidence | Required proof | Delivery |
|---|---|---|---|
| Synthetic SQLite data | Implemented · `src/backend/seed.py`, 10 rows per table | Explicit seed twice preserves later activity | MVP 2 |
| Ownership, tenant keys, exact money | Missing · `db.py` has display names and Float | Cross-owner denial, stable decimal totals | MVP 2 |
| PostgreSQL, Alembic | Missing · create_all on import | Fresh upgrade, legacy mapping and rollback rehearsal | MVP 2 |
| Order status and details | Implemented · `src/tools.py` | Authorized lookup and masked output | MVP 2 |
| Shipment tracking | Simulated · status-to-message map | Synthetic events and investigation path | Later 6 |
| Cancellation, return and replacement | Missing · FAQ text only | Distinct request types and verified outcomes | Later 6 |
| Refund check | Partial · delivery plus first refund status | Payment, ownership, balance and state validated atomically | MVP 2–4 |
| Refund initiation | Partial · writes requested only | One action, one approval, one mock receipt | MVP 4 |
| Payment processing | Simulated · mutable method/status fields | Explicit pending-only transition and confirmation | MVP 2 |
| Failure, dispute and reconciliation | Missing · no transaction events | Duplicate evidence leads to investigation without a charge | Later 6 |
| Intent routing | Implemented · five edges, scripted tests | Typed plan, clarify missing slots and verify decisions | MVP 3 |
| Decomposition and handoff | Missing · one branch then END | Two independent tasks tracked through completion | Later 3/9 |
| Tool execution | Partial · SDK schemas and specialist subsets | Total call cap, actor checks and typed results | MVP 3–5 |
| Quality verification | Missing · raw tool fallback possible | Contradictory amounts and unsupported claims blocked | MVP 3–4 |
| Session history | Partial · API dictionary, Streamlit state | Same ticket restores validated context after restart | MVP 3 |
| Durable interrupts | Missing · graph compiled without saver | Reopen process and resume same thread | MVP 3–4 |
| Human decision | Missing · no reviewer API | Approve, reject, expire, revalidate and recover | MVP 4 |
| Human escalation | Simulated · warning and random ID | Persisted queue entry and owner-visible status | MVP 3 |
| SLA and notification | Missing · no assignment or dispatch | Due-time test, deduplicated inbox, retry visibility | Core 4–5, optional worker 7 |
| Authentication and RBAC | Missing · session IDs accepted directly | JWT and four role checks on HTTP and tools | MVP 5 |
| Audit and privacy | Partial · JSON logs include raw text | Transaction events, no raw PII in telemetry | MVP 4–5 |
| FAQ answers | Partial · five keyword rules, static fallback | Reviewed evidence and no-answer path | Core 6 |
| TrustRAG and MCP | Missing · local wrappers only | Tenant-scoped contract, denial and outage tests | Optional 6 |
| Provider selection | Partial · Gemini then optional Groq, quota rotation | Explicit Groq path and offline adapter, validated fallback | Core 7 |
| Rate limits, deadline, breaker | Missing · broad fixed retry only | Fault injection and bounded work | Core 3/7 |
| Cache | Partial · unbounded full FAQ result | No personal replay, version-aware evidence cache | Remove unsafe cache 3, Redis optional 7 |
| Usage and monitoring | Partial · token sums, request latency | Linked spans, cost provenance and error percentiles | Core 7 |
| FastAPI | Implemented · health and chat | Readiness, tickets, decisions and safe errors | MVP 2–5 |
| Streamlit | Implemented · direct graph and trace | Compatible API client with safe presentation | MVP 5 |
| React customer and admin UI | Missing | Responsive customer thread, manager queue and timeline | Core 8 |
| Automated tests | Implemented · 38 offline cases | PostgreSQL races, authenticated E2E, restart and recovery | Every phase |
| Model evaluation | Partial · 21 route labels | Adjudicated benchmark with held-out task outcomes | Core 9 |
| Load and scalability | Missing · no capacity tests | Concurrent requests with invariant and latency reports | Core 9 |
| Packaging and delivery | Partial · Streamlit Dockerfile, pytest CI | Fresh Compose startup, reproducible builds and restore | Core 10 |

## Documentation reconciliation

| Claim or implication | Finding | Safe wording for a future README |
|---|---|---|
| README requires Gemini | `get_llm` accepts configured Groq alone if its adapter and the eagerly imported Google dependency are installed | At least one supported provider is needed for live chat |
| Escalation promises a person will follow up | `escalate_to_human` logs only. No queue, sender or assignee | A simulated escalation reference is returned |
| Graph holds conversation memory | `api.py` and `app.py` own it. The graph receives history from each caller | Follow-up context lasts within the active process or UI session |
| Payments only processed while pending | `process_payment` excludes two states, accepts other strings. Failed-state probe succeeded | Existing paid and refunded payments are refused |
| Refund route includes status and returns | No dedicated refund status, returns or replacement tool. FAQ return criteria are not executed | Demo checks delivery and existing request status, then records a request |
| FAQ cache means no model call | Router executes before cache access. Cached traces may describe a previous turn | Cache skips repeat specialist work only |
| README describes identical screenshot requests | Capture scripts use 1004 in Streamlit and 1001 in Swagger | Same orchestration code, separate example inputs |
| Every request logged | Middleware emits after `call_next` returns. An exception can skip it | Completed responses include timing logs |
| 100% routing and zero cost | README-reported, without an independently reproduced run record | Publish dataset, model revision, conditions, counts and measured usage together |
| 38 tests | Independently confirmed. Model and API chat stubs limit the inference | 38 offline tests pass in the [recorded environment](BASELINE_EVALUATION.md) |

No README, configuration or application edits are included in Phase 1.
