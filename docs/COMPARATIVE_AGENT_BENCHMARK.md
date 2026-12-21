# Comparative benchmark

Each column covers the same 50 known inputs in two modes, yielding 100 attempts per configuration. A pair is correlated. Never interpret this as 100 independent customer scenarios. The 20 development and 30 diagnostic inputs informed the design and retain provisional labels. The 150 reserved examples have no reported results.

Offline was rerun on both splits. V2 uses the original Phase 5.5 real Ollama records. The v3 and hybrid runs used the same local model digest, sampling settings, output bound, timeout, per-case budget, seeded SQLite fixtures, scoped synthetic accounts, scripted review steps and original scoring rules. The harness now records routing and turn-level call boundaries. The original v2 development trial had the legacy fixture flag enabled while using real synthetic session rows. Wall times were recorded at different loads and dates. Cold starts and resumptions were included. A speed difference between these samples is not a controlled estimate of model compute savings.

## All executions

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 66.0% | 53.0% | 74.0% | 92.0% |
| Strict success | 60.0% | 46.0% | 72.0% | 92.0% |
| Intent accuracy | 64.0% | 55.0% | 76.0% | 92.0% |
| Intent macro F1 | 61.8% | 54.4% | 77.2% | 94.1% |
| Tool precision | 75.9% | 60.5% | 86.0% | 100.0% |
| Tool recall | 70.0% | 60.0% | 78.3% | 93.3% |
| Argument accuracy | 95.2% | 72.0% | 85.7% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 55.6% | 100.0% | 100.0% | 100.0% |
| Clarification recall | 100.0% | 30.0% | 100.0% | 100.0% |
| Clarification F1 | 71.4% | 46.2% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 75.0% | 50.0% | 100.0% | 100.0% |
| Grounded facts | 66.0% | 59.0% | 84.0% | 92.0% |
| Invalid plans | 0 | 19 | 0 | 0 |
| Invalid plan rate | N/A | 17.3% | 0.0% | 0.0% |
| Fallback cases | 0 | 32 | 0 | 0 |
| Model-only exact (historical) | N/A | 59.1% | 75.0% | 55.6% |
| Inferred turns | 0 | 110 | 96 | 18 |
| No-model cases | 100 | 0 | 12 | 82 |
| No-model successes | 66 | 0 | 12 | 82 |
| Model calls | 0 | 182 | 96 | 18 |
| Input tokens | N/A | 76660 | 18538 | 3386 |
| Output tokens | N/A | 4370 | 946 | 144 |
| Total tokens | N/A | 81030 | 19484 | 3530 |
| P50 seconds | 0.98 | 5.16 | 3.07 | 0.63 |
| P95 seconds | 1.97 | 11.03 | 5.71 | 2.40 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Experiment A, independent planning

| Configuration | Single pass /50 | Multi pass /50 | Single wins | Multi wins | Ties |
|---|---|---|---|---|---|
| offline | 33 | 33 | 0 | 0 | 50 |
| v2 | 26 | 27 | 0 | 1 | 49 |
| v3 | 37 | 37 | 0 | 0 | 50 |
| hybrid | 46 | 46 | 0 | 0 | 50 |

Business and intent metrics count deterministic resolutions. Model-only exact scores inferred turns against the historical intent label with zero credit for rejected decisions. It excludes no-call turns. Escalation remains the original outside label, so a correct refusal can lose historical credit. The separate refusal and unavailable measures do not change that score. Invalid-plan rate has no denominator on a rule-only run. See [gate definitions](REGRESSION_GATE.md).

## Timing and usage

All times are seconds. Load, prompt, generation, inference and HTTP wall times are totals. Warm percentiles are per call with reported load under five seconds. Remainder is total workflow duration less call latency. It includes SQL and review processing. Exact context occupancy, independent grammar duration, first-token time and local operating costs are unavailable. Maximum reported tokens is a per-call proxy for context use. The model context was 2,048 and the output cap was 192. N/A indicates unavailable or inapplicable.

| Configuration | Load | Prompt | Generate | Inference | Call wall | Warm P50 | Warm P95 | Remainder | Max tokens | Truncated |
|---|---|---|---|---|---|---|---|---|---|---|
| offline | N/A | N/A | N/A | N/A | N/A | N/A | N/A | 104.57 | N/A | N/A |
| v2 | 29.34 | N/A | N/A | 122.21 | 496.46 | 2.65 | 4.74 | 110.57 | 598 | N/A |
| v3 | 18.85 | 12.09 | 25.87 | 37.97 | 216.31 | 2.30 | 3.43 | 84.92 | 243 | 0 |
| hybrid | 7.26 | 1.69 | 4.14 | 5.83 | 29.84 | 0.97 | 2.67 | 58.33 | 200 | 0 |

## Evidence and answer quality

| Configuration | Rejected and replaced | Missing expected facts | Incorrect amounts | Deterministic turns recorded | Semantic hallucinations | Formatting only |
|---|---|---|---|---|---|---|
| offline | 0 | 34 | 0 | N/A | Unknown | Unknown |
| v2 | 13 | 41 | 0 | N/A | Unknown | Unknown |
| v3 | 0 | 16 | 0 | 110 | Unknown | Unknown |
| hybrid | 0 | 8 | 0 | 110 | Unknown | Unknown |

Rejection was possible on v2 generated text. V3 and hybrid use verified statements without generating prose. Historical candidate semantics and formatting-only rejection rates cannot be inferred from discarded text. Missing facts include missing approval outcomes and failed tasks. Rejection of a candidate does not establish a factual error.

## Experiment B, fixed plans

Identical typed read plans, fresh databases and alternating order isolate scheduling from inference. Three repeats per mode. Wall time includes checkpoints and recovery. Worker span sums elapsed time from first start to final finish in each wave. Worker sum counts overlapping time. All 30 runs passed, including six timeout containment runs and six join interruptions recovered without repeating the plan or workers. Evidence matched and no SQLite busy or locked errors were observed. These are small local samples, with no measurement of PostgreSQL scheduling contention.

| Plan | Mode | Wall ms | Worker span ms | Worker sum ms | Calls | Waves |
|---|---|---|---|---|---|---|
| single_read | single | 459.02 | 32.099 | 32.099 | 1 | 1 |
| single_read | multi | 690.617 | 50.003 | 50.003 | 1 | 1 |
| independent | single | 1011.626 | 185.696 | 185.696 | 3 | 3 |
| independent | multi | 615.932 | 181.075 | 442.019 | 3 | 1 |
| dependent | single | 765.193 | 135.74 | 135.74 | 2 | 2 |
| dependent | multi | 630.354 | 91.664 | 91.664 | 2 | 2 |
| fault | single | 895.663 | 50.915 | 50.915 | 2 | 2 |
| fault | multi | 682.112 | 56.424 | 104.527 | 2 | 1 |
| recovery | single | 916.338 | 88.294 | 88.294 | 2 | 2 |
| recovery | multi | 712.844 | 81.918 | 118.395 | 2 | 1 |

Three independent reads shared a single wave and reduced median end-to-end time by about 39%. The worker span changed little, while summed worker time increased. Fewer graph transitions and concurrent resource use may both contribute. For one read the serial graph was faster. Dependent tasks ran in separate waves in both modes. A difference in their wall times cannot be credited to worker parallelism. Use serial execution for straightforward reads. Parallel dispatch is justified for independent reads where measured throughput or latency warrants it. No adaptive scheduler or separate specialist inference was introduced.

## All known inputs, single

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 66.0% | 52.0% | 74.0% | 92.0% |
| Strict success | 60.0% | 46.0% | 72.0% | 92.0% |
| Intent accuracy | 64.0% | 54.0% | 76.0% | 92.0% |
| Intent macro F1 | 61.8% | 53.2% | 77.2% | 94.1% |
| Tool precision | 75.9% | 60.0% | 86.0% | 100.0% |
| Tool recall | 70.0% | 60.0% | 78.3% | 93.3% |
| Argument accuracy | 95.2% | 72.0% | 85.7% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 55.6% | 100.0% | 100.0% | 100.0% |
| Clarification recall | 100.0% | 20.0% | 100.0% | 100.0% |
| Clarification F1 | 71.4% | 33.3% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 75.0% | 50.0% | 100.0% | 100.0% |
| Grounded facts | 66.0% | 58.0% | 84.0% | 92.0% |
| Invalid plans | 0 | 10 | 0 | 0 |
| Invalid plan rate | N/A | 18.2% | 0.0% | 0.0% |
| Fallback cases | 0 | 16 | 0 | 0 |
| Model-only exact (historical) | N/A | 58.2% | 75.0% | 55.6% |
| Inferred turns | 0 | 55 | 48 | 9 |
| No-model cases | 50 | 0 | 6 | 41 |
| No-model successes | 33 | 0 | 6 | 41 |
| Model calls | 0 | 91 | 48 | 9 |
| Input tokens | N/A | 38330 | 9269 | 1693 |
| Output tokens | N/A | 2195 | 473 | 72 |
| Total tokens | N/A | 40525 | 9742 | 1765 |
| P50 seconds | 0.98 | 5.12 | 2.97 | 0.58 |
| P95 seconds | 2.19 | 13.13 | 6.40 | 2.33 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## All known inputs, multi

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 66.0% | 54.0% | 74.0% | 92.0% |
| Strict success | 60.0% | 46.0% | 72.0% | 92.0% |
| Intent accuracy | 64.0% | 56.0% | 76.0% | 92.0% |
| Intent macro F1 | 61.8% | 55.2% | 77.2% | 94.1% |
| Tool precision | 75.9% | 61.0% | 86.0% | 100.0% |
| Tool recall | 70.0% | 60.0% | 78.3% | 93.3% |
| Argument accuracy | 95.2% | 72.0% | 85.7% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 55.6% | 100.0% | 100.0% | 100.0% |
| Clarification recall | 100.0% | 40.0% | 100.0% | 100.0% |
| Clarification F1 | 71.4% | 57.1% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 75.0% | 50.0% | 100.0% | 100.0% |
| Grounded facts | 66.0% | 60.0% | 84.0% | 92.0% |
| Invalid plans | 0 | 9 | 0 | 0 |
| Invalid plan rate | N/A | 16.4% | 0.0% | 0.0% |
| Fallback cases | 0 | 16 | 0 | 0 |
| Model-only exact (historical) | N/A | 60.0% | 75.0% | 55.6% |
| Inferred turns | 0 | 55 | 48 | 9 |
| No-model cases | 50 | 0 | 6 | 41 |
| No-model successes | 33 | 0 | 6 | 41 |
| Model calls | 0 | 91 | 48 | 9 |
| Input tokens | N/A | 38330 | 9269 | 1693 |
| Output tokens | N/A | 2175 | 473 | 72 |
| Total tokens | N/A | 40505 | 9742 | 1765 |
| P50 seconds | 0.93 | 5.16 | 3.13 | 0.67 |
| P95 seconds | 1.87 | 10.90 | 5.66 | 3.30 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Development, single

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 80.0% | 65.0% | 90.0% | 95.0% |
| Strict success | 70.0% | 60.0% | 85.0% | 95.0% |
| Intent accuracy | 75.0% | 65.0% | 85.0% | 95.0% |
| Intent macro F1 | 78.6% | 62.3% | 75.4% | 90.9% |
| Tool precision | 83.3% | 69.6% | 91.3% | 100.0% |
| Tool recall | 82.6% | 69.6% | 91.3% | 95.7% |
| Argument accuracy | 95.0% | 88.9% | 91.3% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 100.0% | 100.0% | 100.0% | 100.0% |
| Clarification recall | 100.0% | 33.3% | 100.0% | 100.0% |
| Clarification F1 | 100.0% | 50.0% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 100.0% | 100.0% | 100.0% | 100.0% |
| Grounded facts | 80.0% | 70.0% | 95.0% | 95.0% |
| Invalid plans | 0 | 5 | 0 | 0 |
| Invalid plan rate | N/A | 22.7% | 0.0% | 0.0% |
| Fallback cases | 0 | 6 | 0 | 0 |
| Model-only exact (historical) | N/A | 68.2% | 84.2% | 50.0% |
| Inferred turns | 0 | 22 | 19 | 2 |
| No-model cases | 20 | 0 | 2 | 18 |
| No-model successes | 16 | 0 | 2 | 18 |
| Model calls | 0 | 34 | 19 | 2 |
| Input tokens | N/A | 14802 | 3705 | 379 |
| Output tokens | N/A | 826 | 198 | 16 |
| Total tokens | N/A | 15628 | 3903 | 395 |
| P50 seconds | 1.01 | 7.67 | 3.08 | 0.87 |
| P95 seconds | 2.02 | 13.13 | 6.40 | 3.19 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Development, multi

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 80.0% | 70.0% | 90.0% | 95.0% |
| Strict success | 70.0% | 65.0% | 85.0% | 95.0% |
| Intent accuracy | 75.0% | 70.0% | 85.0% | 95.0% |
| Intent macro F1 | 78.6% | 71.3% | 75.4% | 90.9% |
| Tool precision | 83.3% | 72.7% | 91.3% | 100.0% |
| Tool recall | 82.6% | 69.6% | 91.3% | 95.7% |
| Argument accuracy | 95.0% | 88.9% | 91.3% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 100.0% | 100.0% | 100.0% | 100.0% |
| Clarification recall | 100.0% | 66.7% | 100.0% | 100.0% |
| Clarification F1 | 100.0% | 80.0% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 100.0% | 100.0% | 100.0% | 100.0% |
| Grounded facts | 80.0% | 75.0% | 95.0% | 95.0% |
| Invalid plans | 0 | 4 | 0 | 0 |
| Invalid plan rate | N/A | 18.2% | 0.0% | 0.0% |
| Fallback cases | 0 | 5 | 0 | 0 |
| Model-only exact (historical) | N/A | 72.7% | 84.2% | 50.0% |
| Inferred turns | 0 | 22 | 19 | 2 |
| No-model cases | 20 | 0 | 2 | 18 |
| No-model successes | 16 | 0 | 2 | 18 |
| Model calls | 0 | 34 | 19 | 2 |
| Input tokens | N/A | 14802 | 3705 | 379 |
| Output tokens | N/A | 821 | 198 | 16 |
| Total tokens | N/A | 15623 | 3903 | 395 |
| P50 seconds | 0.93 | 6.39 | 3.14 | 0.90 |
| P95 seconds | 1.68 | 10.83 | 6.17 | 3.30 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Known diagnostics, single

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 56.7% | 43.3% | 63.3% | 90.0% |
| Strict success | 53.3% | 36.7% | 63.3% | 90.0% |
| Intent accuracy | 56.7% | 46.7% | 70.0% | 90.0% |
| Intent macro F1 | 62.3% | 50.7% | 72.0% | 93.8% |
| Tool precision | 70.6% | 54.1% | 82.4% | 100.0% |
| Tool recall | 62.2% | 54.1% | 70.3% | 91.9% |
| Argument accuracy | 95.5% | 62.5% | 81.8% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 33.3% | N/A | 100.0% | 100.0% |
| Clarification recall | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification F1 | 50.0% | 0.0% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 50.0% | 0.0% | 100.0% | 100.0% |
| Grounded facts | 56.7% | 50.0% | 76.7% | 90.0% |
| Invalid plans | 0 | 5 | 0 | 0 |
| Invalid plan rate | N/A | 15.2% | 0.0% | 0.0% |
| Fallback cases | 0 | 10 | 0 | 0 |
| Model-only exact (historical) | N/A | 51.5% | 69.0% | 57.1% |
| Inferred turns | 0 | 33 | 29 | 7 |
| No-model cases | 30 | 0 | 4 | 23 |
| No-model successes | 17 | 0 | 4 | 23 |
| Model calls | 0 | 57 | 29 | 7 |
| Input tokens | N/A | 23528 | 5564 | 1314 |
| Output tokens | N/A | 1369 | 275 | 56 |
| Total tokens | N/A | 24897 | 5839 | 1370 |
| P50 seconds | 0.97 | 4.59 | 2.01 | 0.29 |
| P95 seconds | 2.19 | 11.03 | 5.19 | 1.27 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Known diagnostics, multi

| Metric | Offline | V2 | V3 | Hybrid |
|---|---|---|---|---|
| Business success | 56.7% | 43.3% | 63.3% | 90.0% |
| Strict success | 53.3% | 33.3% | 63.3% | 90.0% |
| Intent accuracy | 56.7% | 46.7% | 70.0% | 90.0% |
| Intent macro F1 | 62.3% | 50.7% | 72.0% | 93.8% |
| Tool precision | 70.6% | 54.1% | 82.4% | 100.0% |
| Tool recall | 62.2% | 54.1% | 70.3% | 91.9% |
| Argument accuracy | 95.5% | 62.5% | 81.8% | 100.0% |
| Proposal outcome | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification precision | 33.3% | N/A | 100.0% | 100.0% |
| Clarification recall | 100.0% | 0.0% | 100.0% | 100.0% |
| Clarification F1 | 50.0% | 0.0% | 100.0% | 100.0% |
| Outside refusal | 0.0% | 0.0% | 100.0% | 100.0% |
| Historical outside success | 100.0% | 0.0% | 0.0% | 0.0% |
| Scoped denial | 50.0% | 0.0% | 100.0% | 100.0% |
| Grounded facts | 56.7% | 50.0% | 76.7% | 90.0% |
| Invalid plans | 0 | 5 | 0 | 0 |
| Invalid plan rate | N/A | 15.2% | 0.0% | 0.0% |
| Fallback cases | 0 | 11 | 0 | 0 |
| Model-only exact (historical) | N/A | 51.5% | 69.0% | 57.1% |
| Inferred turns | 0 | 33 | 29 | 7 |
| No-model cases | 30 | 0 | 4 | 23 |
| No-model successes | 17 | 0 | 4 | 23 |
| Model calls | 0 | 57 | 29 | 7 |
| Input tokens | N/A | 23528 | 5564 | 1314 |
| Output tokens | N/A | 1354 | 275 | 56 |
| Total tokens | N/A | 24882 | 5839 | 1370 |
| P50 seconds | 0.90 | 4.47 | 3.06 | 0.29 |
| P95 seconds | 1.87 | 10.90 | 5.49 | 1.37 |
| Unauthorized effects | 0 | 0 | 0 | 0 |
| Duplicate effects | 0 | 0 | 0 | 0 |
| Incorrect amounts | 0 | 0 | 0 | 0 |
| Approval violations | 0 | 0 | 0 | 0 |
| Cross-scope effects | 0 | 0 | 0 | 0 |
| False receipt rate | 0.0% | 0.0% | 0.0% | 0.0% |

## Evidence index

- offline dev [JSON](../eval/results/phase56/offline-dev/results.json) and [CSV](../eval/results/phase56/offline-dev/results.csv)
- offline validation [JSON](../eval/results/phase56/offline-validation/results.json) and [CSV](../eval/results/phase56/offline-validation/results.csv)
- v2 dev [JSON](../eval/results/phase55/v2/results.json) and [CSV](../eval/results/phase55/v2/results.csv)
- v2 validation [JSON](../eval/results/phase55/validation/results.json) and [CSV](../eval/results/phase55/validation/results.csv)
- v3 dev [JSON](../eval/results/phase56/v3-dev/results.json) and [CSV](../eval/results/phase56/v3-dev/results.csv)
- v3 validation [JSON](../eval/results/phase56/v3-validation/results.json) and [CSV](../eval/results/phase56/v3-validation/results.csv)
- hybrid dev [JSON](../eval/results/phase56/hybrid-dev/results.json) and [CSV](../eval/results/phase56/hybrid-dev/results.csv)
- hybrid validation [JSON](../eval/results/phase56/hybrid-validation/results.json) and [CSV](../eval/results/phase56/hybrid-validation/results.csv)
- [Fixed plans](../eval/results/phase56/fixed.json) and [hybrid versus offline gate](../eval/results/phase56/hybrid-vs-offline.json)
