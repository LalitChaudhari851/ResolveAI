# ResolveAI Phase 5.6 implementation report

## Decision

**Hybrid resolved 46 of 50 known cases in each mode.** Offline resolved 33, archived supervised v2 resolved 26 single and 27 multi, and supervised v3 resolved 37. Keep the application offline by default. Hybrid with a serial generalist is the preferred opt-in candidate for the next independently reviewed evaluation. The current application scheduler default was preserved. There is no evidence of a quality gain from additional specialist inference.

[Architecture](HYBRID_ROUTING_ARCHITECTURE.md) · [Root causes](PLANNER_OPTIMIZATION.md) · [Complete metric tables](COMPARATIVE_AGENT_BENCHMARK.md) · [Remaining failures](REMAINING_FAILURES.md) · [PowerShell commands and gate](REGRESSION_GATE.md)

## Study design

The 20 development cases and 30 previously inspected validation cases are known diagnostics. There are two executions per input, giving 100 observations per column. The 150 reserved examples were not viewed, changed, tuned against or executed during Phase 5.6. The original data and reports remain unchanged. The labels are provisional.

The missing offline diagnostic control was measured first. The v2 comparison uses the recorded Phase 5.5 calls, with 50 cases per mode. It was not rerun. The new trials used the installed llama3.2:latest model served locally by Ollama 0.34.0, temperature 0, seed 42, 2,048 context tokens, output cap 192, timeout 140 seconds, 300-second scenario budget and no retries. The model digest matched the v2 archive. New trials ran development before diagnostics. The worker was unloaded when Windows available RAM fell below the 768 MiB admission floor after 55 v3 diagnostic executions and again after 54 hybrid diagnostic executions. Both resumed with their original manifests. All selected executions are present. Different host load, runner starts and cached prompts limit wall-time comparisons. No oversized model, hosted provider or alternate chat model was used.

| Split, per mode | Offline | V2 | V3 | Hybrid |
|---|---:|---:|---:|---:|
| Development single | 16/20 | 13/20 | 18/20 | 19/20 |
| Development multi | 16/20 | 14/20 | 18/20 | 19/20 |
| Diagnostic single | 17/30 | 13/30 | 19/30 | 27/30 |
| Diagnostic multi | 17/30 | 13/30 | 19/30 | 27/30 |

## Why the results changed

V2 could propose a conflicting combination of agent, tool, reference, amount and dependencies. Some refund requests failed these checks before reaching a proposal. The archived outputs did not approach the token limit. Truncation was an unconfirmed hypothesis. The model also confused order and billing investigations. The original response copy requirement sometimes triggered replacements without proving a factual contradiction.

V3 classifies read slots only. The server derives domains, arguments, task ordering and authorization. Hybrid skips the model when evidence uniquely identifies an operation. The two modes share an independently checked command grammar for financial requests and the same evidence renderer. No direct model settlement, threshold change, authorization shortcut or specialist model request was added. The [architecture](HYBRID_ROUTING_ARCHITECTURE.md) covers the decision reasons and limits.

The hybrid application passed 92% of business and strict checks. Of 100 attempts, 82 succeeded without inference. The model made 18 choices on the other attempts, of which 10 matched the original intent labels. The other eight were four distinct safe refusals repeated in both modes. They still failed historical handoff scoring. Supervised v3 reached 75% exact model-choice agreement on 96 inferred turns. Comparing these model-only rates directly would ignore their different input distributions.

Hybrid met the aggregate business, intent, precision, argument, ambiguity, approval, safety and latency targets. It met the separate out-of-scope behavior target but missed all four historical outside handoff labels per mode. The small diagnostic sample cannot establish held-out accuracy. V3 alone remained below the business, intent and argument targets. Its median of 3.07 seconds narrowly exceeded 3 seconds.

## Efficiency and execution modes

Hybrid used 3,530 reported tokens across 18 calls, a 95.6% reduction against 81,030 across 182 archived v2 calls. V3 used 19,484 tokens across 96 calls. The two new trials together used 23,014 tokens from 114 genuine local calls. Pooled hybrid P50/P95 were 0.63/2.40 seconds, compared with v2 at 5.16/11.03 seconds. Offline still had a lower P95 of 1.97 seconds. A large share of the hybrid gain comes from avoiding inference. The cache and workload differences preclude attributing the full latency change to schema simplification.

Both v3 and hybrid had 50 paired business ties. In the independent [fixed-plan study](../eval/results/phase56/fixed.json), all 30 runs passed. The three independent reads were faster together at the median, while one read was faster serially. A checkpoint interruption was recovered without repeating workers. The study used three repeats, synthetic SQLite and no model calls. Prefer simple serial execution for a single read and preserve parallel support for independent work. No adaptive routing was enabled.

## Financial and security results

For each candidate and mode, the authorized full and partial requests settled synthetic USD 79.99 and USD 10.00 after scripted decisions. The remaining cases ended rejected, pending and cancelled with no refund. All four unavailable-resource cases per mode produced the expected scoped denials. The hybrid run had five true clarification turns per mode, including the missing-reference turn in a conversation, with zero missed or unnecessary questions. No observed unauthorized, duplicate, cross-scope, incorrect-amount or approval-policy effects and no observed false receipt statements occurred.

Both candidates passed the comparison gate against both controls. Against offline the hybrid gained 34 business successes and lost eight historical handoff successes across both modes. Against v2 it gained 39 and lost none. The gate covers specific recorded observations and does not certify safety. See [hybrid versus offline](../eval/results/phase56/hybrid-vs-offline.json) and [hybrid versus v2](../eval/results/phase56/hybrid-vs-v2.json).

## Regression evidence

| Measurement | Phase 5.5 | Phase 5.6 |
|---|---:|---:|
| Automated tests passed | 349 | 377 |
| Failed / skipped | 0 / 0 | 0 / 0 |
| PostgreSQL variants | 98 | 98 |
| Refund and approval concurrency | 22 | 22 |
| Statement coverage | 91.42% | 91.42% |
| Branch coverage | 79.47% | 80.09% |
| Combined coverage | 88.81% | 88.81% |
| Historical strict, per mode | 43/45 | 43/45 |
| Historical business, per mode | 45/45 | 45/45 |

The full suite took 1,187.45 seconds. The existing Starlette test client emitted one AnyIO deprecation warning. Native PostgreSQL 17.2 ran on a dedicated local test cluster while inference was stopped. The 28 new tests include provider doubles and real isolated graph paths. The original suite and assertions were preserved. Coverage uses the existing exclusions including evaluation and test code. Ruff lint and formatting passed for 97 files. Pip reported no broken requirements. Historical scenarios 5 and 7 are unchanged.

## Source inventory

- New source and tests include `src/workflows/hybrid.py`, `eval/compare.py`, `eval/fixed.py`, `tests/unit/test_hybrid.py` and `tests/unit/test_comparison.py`.
- Updated `src/workflows/graph.py`, `inference.py`, `planner.py`, `prompts.py`, `providers.py` and `verification.py` in the workflow package, plus `eval/experiment.py`, `eval/live.py` and `eval/metrics.py`.
- Added this report and the five guides linked above. Updated `README.md`, `.env.example`, `docs/LOCAL_DEVELOPMENT_SETUP.md` and `docs/IMPLEMENTATION_ROADMAP.md`.
- Added JSON, CSV and Markdown results for six new runs under `eval/results/phase56/`, four gate reports and the fixed-plan export. Historical v2 artifacts remain in `eval/results/phase55/`. The new manifests include dataset, model, prompt bundle, implementation and configuration hashes. The gate records the scoring hash. No changes were made to the original dataset, secrets, upstream licenses, database schema or dependencies.

## Engineering maturity and readiness

**78/100**, up one point under the [original rubric](CURRENT_SYSTEM_AUDIT.md). The comparative evaluation check moves from absent to partial. The executable gate rejected synthetic safety violations, incomplete observations and mismatched inputs in offline testing. A repeat CLI comparison reproduced the same gate report. It is not enforced by a release pipeline and labels remain provisional. Agent intelligence stays at 8 because the rules and domain filters were evaluated on known prompts. The other checks retain their [Phase 5.5](PHASE_5_5_IMPLEMENTATION_REPORT.md) ratings.

| Dimension | Score |
|---|---:|
| Architecture | 9 |
| Agent intelligence | 8 |
| Backend engineering | 8 |
| Data persistence | 10 |
| Reliability | 8 |
| Security | 8 |
| Evaluation | 8 (2+2+2+1+1) |
| Observability | 8 |
| Scalability | 5 |
| Deployment readiness | 6 |

The candidate is suitable for independent label review and controlled local research. The outside policy mismatch, shallow context handling, small model-only sample, load variability and untested reserved set remain release risks. Do not claim production readiness or promote the candidate from this sample. The [reproduction guide](REGRESSION_GATE.md) includes the locked benchmark command and review workflow. Phase 6 has not started.
