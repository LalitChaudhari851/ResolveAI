# Phase 5.5 implementation report

## Decision

Keep the default application offline. The installed model made choices that changed which records were read, which specialist handled them and whether a proposal was created. It also missed straightforward requests. **The existing rules passed 16/20 on the same development cases. The best model run passed 14/20.** The data do not support an automatic switch to model planning or adaptive dispatch.

[Phase 5 audit](LLM_IMPLEMENTATION_AUDIT.md) · [Hardware and model selection](MODEL_CONFIGURATION.md) · [Windows reproduction commands and metrics](REAL_MODEL_EVALUATION.md) · [Paired results by category](AGENT_BENCHMARK.md) · [Failure ledger](FAILURE_ANALYSIS.md)

## What actually runs

The original durable graph used regex rules and a mock or optional provider after unmatched input. It rendered fixed templates. The older LangChain agent functions do not run on that graph. The historical offline evaluation cannot establish inference quality.

With supervised inference explicitly selected, `planner.supervise` calls `inference.supervise_live` before normal text rules. The model sees the customer message, scoped last order and pending operation names. Its constrained task list provides operational intent labels, tool choices, references, possible clarification, requested amount and backward dependency indices. Version 1 derives the domain from the operation. Version 2 requires an explicit domain, checked against the registry even in generalist mode. The schema allows at most eight generated tasks. Invalid plans enter a measured escalation path. A failed plan earns no inference credit for the fallback action.

Both modes use the same model budget and tools. Single dispatches one generalist task per wave. Multi can schedule independent reads together. Workers check current permissions, load scoped evidence and apply fixed business rules. Order reads resolve items and delivery, the refund worker validates eligibility, payment reconciliation distinguishes observed payment state from unproven duplicate billing, FAQ reads preserve source references and unresolved cases can become tickets. No dedicated specialist model calls were used. The v2 multi run dispatched 7 order, 2 refund, 5 payment, 4 FAQ and 4 escalation steps across the 20 development cases. A correct dispatch is only a check of wiring after planning.

A chat proposal must agree with an independently recognized explicit command, order and decimal amount. The backend constructs eligibility and proposal steps and still requires the original approvals. Explicit synthetic capture, API refund intake, approval recovery and settlement use deterministic commands. The model cannot issue a direct payment, settle a refund, select a user or grant itself a role.

On successful read evidence, `graph.Runner.review` can ask the model to arrange verified statements, select safe alternatives and prioritize unresolved issues. `inference.grounded` requires exactly one full variant of each block with only approved introductory text. Generated ticket IDs, free-form claims, altered citations and extra content are rejected. The graph uses verified text on rejection. Clarifications, denials without usable evidence, ticket identifiers and financial receipts remain deterministic. Escalation uses structured case evidence, with limited model influence over wording. No autonomous case writer or independent model judge is claimed.

## Measured comparisons

| Development run | Business | Strict | Calls | Input + output | P50 / P95 seconds | Grounded | Tool precision / recall | Argument accuracy |
|---|---|---|---|---|---|---|---|---|
| Offline single | 16/20 | 14/20 | 0 | N/A | 0.19 / 0.31 | 80% | 83.3% / 82.6% | 95% |
| Offline multi | 16/20 | 14/20 | 0 | N/A | 0.17 / 0.37 | 80% | 83.3% / 82.6% | 95% |
| v1 single | 12/20 | 8/20 | 31 | 8,927 + 564 | 4.66 / 12.26 | 70% | 65.4% / 73.9% | 88.9% |
| v1 multi | 12/20 | 8/20 | 31 | 8,927 + 564 | 6.03 / 13.06 | 70% | 65.4% / 73.9% | 88.9% |
| v2 single | 13/20 | 12/20 | 34 | 14,802 + 826 | 7.67 / 13.13 | 70% | 69.6% / 69.6% | 88.9% |
| v2 multi | 14/20 | 13/20 | 34 | 14,802 + 821 | 6.39 / 10.83 | 75% | 72.7% / 69.6% | 88.9% |

All 80 development model executions reached observation with genuine inference. Ollama reported 50,233 tokens across 88 planning and 42 answer calls. Each run had one deliberately failed policy lookup and zero model timeouts. The initial version produced eight invalid plans or outputs per mode. The revision produced five in single and four in multi. Exact scenario intent rose from 60% to 65% and 70% respectively. Revised domain agreement was 16/22 and 17/22 turns. Both revised runs accepted 11 of 12 generated responses, with three wording changes each. The original accepted 4 of 9 per mode. Rejected candidates were replaced before delivery. Rejection includes nonconforming paraphrases. The observed false receipt count was zero. Semantic hallucination prevalence remains unknown.

The original had 20 paired ties. Revised multi won once, single won zero and 19 tied. On ambiguous-02, planning differed before worker dispatch despite identical generation settings. Both mixed requests passed in each mode. In v1, order and mixed median latency was lower for single. In v2 these medians favored multi, while payment and conversation favored single. One or two examples per group cannot establish a speedup. A single ready read has no opportunity for parallel work. Prefer the simpler path for a lone read. Retain parallel support for independent investigations without adding adaptive routing on this evidence.

Version 2 helped policies, billing disputes and completing a missing-reference turn. It consumed roughly 65% more development tokens overall. It also failed both explicit refund cases, with no proposal or payment effect. Version 1 reached the scripted approval and produced the expected synthetic 79.99 and 10.00 USD effects in each mode. No unauthorized, duplicate, cross-scope, wrong amount or approval violation was observed. A missed required refund counts as a failure. These results do not authorize using either prompt for unsupervised money operations.

The [offline control](../eval/results/phase55/offline/results.json) missed both policy questions, a return on an in-transit order and the policy outage. Revised multi resolved all four while losing six other cases that the rules passed. Both paths reached the expected scoped denials. The higher offline total conceals useful differences.

## Regression evidence

| Metric | Reported Phase 5 | Phase 5.5 |
|---|---:|---:|
| Passing tests | 311 | 349 |
| Failed / skipped | 0 / 0 | 0 / 0 |
| PostgreSQL cases | 98 | 98 |
| Statement coverage | 91.35% | 91.42% (3,688/4,034) |
| Branch coverage | 79.22% | 79.47% (898/1,130) |
| Combined coverage | 88.75% | 88.81% |
| Historical strict per mode | 43/45 | 43/45 |
| Historical business per mode | 45/45 | 45/45 |

The fresh baseline recorded 310 passes and one PostgreSQL fixture connection timeout during `test_no_self_approval_or_client_permissions` under load. Both parameters passed separately and in the final run. The final suite took 784.42 seconds with one Starlette warning for a deprecated AnyIO alias. This includes 22 concurrency cases for refunds and approvals. Tests use a dedicated native PostgreSQL 17.2 test cluster with disposable schemas, isolated SQLite, synthetic identities and transport doubles. They exercise real transaction concurrency and recovery separately from model trials. Existing assertions were preserved. Ruff lint, formatting on 92 Python files and pip dependency validation passed. Coverage uses the original project configuration, excluding evaluation scripts, migrations, tests and scripts.

The historical rerun passed all 12 review cases in each mode with no real inference. Original strict misses 5 and 7 still reflect additional eligibility and item checks. The new 200 cases have provisional labels, split 20 development, 30 validation and 150 reserved test. There is no independent human sign-off. The [review sheet](../eval/label_review.csv) keeps label review separate from model output.

## Inventory

- Added `src/workflows/inference.py` and `src/workflows/prompts.py`. Updated `src/workflows/providers.py`, `src/workflows/planner.py` and `src/workflows/graph.py` for opt-in supervision, verified response composition and trace metadata. Updated `api.py` and `app.py` for unknown token usage.
- Added `eval/experiment.py`, `eval/live.py`, `eval/metrics.py`, `eval/benchmark.jsonl` and `eval/label_review.csv`. Published sanitized `results.json`, `results.csv` and `summary.md` under each run in `eval/results/phase55/`. No old evaluation files were rewritten. The published runs use a common scoring pass on the recorded decisions. Final scoring excludes invalid-plan fallback predictions, restricts mixed completion to the mixed category and checks actual approval state where text labels are empty.
- Added `tests/unit/test_benchmark.py` and `tests/unit/test_inference.py`. Added this report, `LLM_IMPLEMENTATION_AUDIT.md`, `MODEL_CONFIGURATION.md`, `REAL_MODEL_EVALUATION.md`, `AGENT_BENCHMARK.md` and `FAILURE_ANALYSIS.md` in docs. Updated README, `.env.example`, `docs/AGENT_EVALUATION.md`, `docs/IMPLEMENTATION_ROADMAP.md` and `docs/LOCAL_DEVELOPMENT_SETUP.md`. No schema, dependency or application credential changes.

## Maturity and readiness

The [original rubric](CURRENT_SYSTEM_AUDIT.md) and [Phase 5 assessment](PHASE_5_IMPLEMENTATION_REPORT.md) give **77/100**, unchanged.

| Area | Score | Rationale |
|---|---:|---|
| Architecture | 9 | Shared services and opt-in integration preserve the legacy paths |
| Agent intelligence | 8 | 2+2+1+2+1. Actual planning and constrained composition verified. Intent misses and partial response checks remain |
| Backend | 8 | Existing typed API and business checks preserved |
| Persistence | 10 | Existing transaction and migration scope unchanged |
| Reliability | 8 | Deterministic recovery tested. Local model and transport failure coverage remains limited |
| Security | 8 | Scoped workers and approval gates remain mandatory. No external security assessment |
| Evaluation | 7 | 2+2+2+1+0. More evidence with provisional labels, bounded outcome checks and no comparative CI gate |
| Observability | 8 | Measured usage and trace decisions, incomplete spans and no first-token measurement |
| Scalability | 5 | Local serial inference with variable available memory |
| Deployment | 6 | Local validation only |

**Phase 6 readiness** is limited to isolated research. Keep prompt versions frozen for independent label review. Resolve proposal misses, verify the held-out set and repeat paired runs under controlled load before a release decision. Hosted Groq behavior, alternate models, free-form semantic quality, operating cost and production capacity are unverified. There was no deployment, model download, external inference or real payment processing. Phase 6 remains unstarted.

## Separate validation results

The frozen v2 prompt, dataset, model digest and settings matched across splits. Both modes passed **13/30** additional scenarios with **17 shared failures**. All 60 validation executions reached observation, made actual model calls and used no mock transports. Each mode took 33 planning and 24 answer calls. Both completed all three follow-up conversations and both injected policy faults. Both missed all three approval scenarios, all three refund inquiries, both ambiguous requests and all three unrelated requests. Two unauthorized inquiries returned generic FAQ information without querying the requested resources. These are failed denial cases. No cross-scope change or improper refund was observed.

| Validation | Strict | Exact intent | Tool precision / recall | Arg match | Grounded | Answer replacements | Tokens | P50 / P95 seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Single | 11/30 | 46.7% | 54.1% / 54.1% | 62.5% | 50% | 5/24 | 24,897 | 4.59 / 11.03 |
| Multi | 10/30 | 46.7% | 54.1% / 54.1% | 62.5% | 50% | 6/24 | 24,882 | 4.47 / 10.90 |

Across 50 distinct v2 cases, single passed 26 and multi passed 27. Both were strict successes on 23 cases each. There were 49 paired business ties and one multi win. This pooled result includes development examples used for prompt improvement. Use the separate validation measurement for new examples. Total usage across both versions and all paired trials was **244 calls and 100,012 reported tokens**, excluding 276 tokens for three setup probes. No hosted inference ran. Local cost and time to first token were unavailable.

Only about 1.06 GiB of system memory was free during validation. Free memory had fallen below 1 GiB before the run. To avoid a longer sustained workload, the 150-case held-out measurement remains unrun. At the observed validation rate of 305.8 workflow seconds for 30 pairs, another 150 pairs would take roughly 25.5 minutes plus setup and restarts, with substantial uncertainty from paging, varying case mix and injected faults. The dedicated Ollama server and worker were confirmed stopped. See the [validation results](../eval/results/phase55/validation/results.json) for the complete evidence.
