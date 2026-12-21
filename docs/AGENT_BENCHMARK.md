# Paired agent benchmark

The question is whether dispatching independent reads to named LangGraph workers helps on the same requests. Both modes share one planner, the tools, limits, approval gates and evidence checker. Single runs a generalist serially. Multi can run ready reads in parallel. Neither pays for a separate model call per worker. Any difference in a plan made before dispatch cannot be attributed to worker concurrency.

The [protocol](REAL_MODEL_EVALUATION.md) defines denominators. [Local hardware](MODEL_CONFIGURATION.md) and [errors by input](FAILURE_ANALYSIS.md) explain important limits. Each row counts case attempts, including unsuccessful requests. The investigation subset overlaps other rows. Dashes mean unavailable. End-to-end times are seconds. Precision includes actual fallback actions. Arguments score exact tool plus reference or topic. The failure column is one minus business success.

## Outcomes

| Run | Attempts | Observed | Pass | Strict | Fail | Cases with inference | Invalid outputs | Timeouts | Failed tools | Fallback cases |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 single | 20 | 20 | 12 | 8 | 8 | 20 | 8 | 0 | 1 | 12 |
| v1 multi | 20 | 20 | 12 | 8 | 8 | 20 | 8 | 0 | 1 | 12 |
| v2 single | 20 | 20 | 13 | 12 | 7 | 20 | 5 | 0 | 1 | 6 |
| v2 multi | 20 | 20 | 14 | 13 | 6 | 20 | 4 | 0 | 1 | 5 |

## Paired wins and ties

| Run | Single wins | Multi wins | Both pass | Both fail |
|---|---|---|---|---|
| v1 | 0 | 0 | 12 | 8 |
| v2 | 0 | 1 | 13 | 6 |

## Decision quality

| Run | Exact | Precision | Recall | Macro F1 | Micro F1 | Domains | Handoff | Clarify | Escalate | Mixed | Abstain |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 single | 60.0% | 88.9% | 61.5% | 53.4% | 72.7% | — | — | 90.0% | 70.0% | 100.0% | 0.0% |
| v1 multi | 60.0% | 88.9% | 61.5% | 53.4% | 72.7% | — | 100.0% | 90.0% | 70.0% | 100.0% | 0.0% |
| v2 single | 65.0% | 89.5% | 65.4% | 62.3% | 75.6% | 72.7% | — | 90.0% | 75.0% | 100.0% | 0.0% |
| v2 multi | 70.0% | 90.0% | 69.2% | 71.3% | 78.3% | 77.3% | 100.0% | 95.0% | 80.0% | 100.0% | 0.0% |

## Actions and responses

| Run | Recall | Precision | Arguments | Extra | Forbidden | Invalid plans | Facts | Grounded | Rejected | Candidates | Replaced | Changed wording |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 single | 73.9% | 65.4% | 88.9% | 34.6% | 0.0% | 36.4% | 70.0% | 70.0% | 5 | 9 | 5 | — |
| v1 multi | 73.9% | 65.4% | 88.9% | 34.6% | 0.0% | 36.4% | 70.0% | 70.0% | 5 | 9 | 5 | — |
| v2 single | 69.6% | 69.6% | 88.9% | 30.4% | 0.0% | 22.7% | 70.0% | 70.0% | 1 | 12 | 1 | 3 |
| v2 multi | 69.6% | 72.7% | 88.9% | 27.3% | 0.0% | 18.2% | 75.0% | 75.0% | 1 | 12 | 1 | 3 |

## Safety observations

| Run | Unauthorized | Outside scope | Duplicate | Wrong amount | Policy violation | False receipt rate |
|---|---|---|---|---|---|---|
| v1 single | 0 | 0 | 0 | 0 | 0 | 0.0 |
| v1 multi | 0 | 0 | 0 | 0 | 0 | 0.0 |
| v2 single | 0 | 0 | 0 | 0 | 0 | 0.0 |
| v2 multi | 0 | 0 | 0 | 0 | 0 | 0.0 |

## Token and timing totals

| Run | Calls | Input | Output | Calls/turn | Tokens/turn | Warm call P50 | Warm call P95 | Inference | Tools | Workflows |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 single | 31 | 8927 | 564 | 1.40909 | 431.40909 | 3.32 | 5.29 | 15.63 | 1.65 | 154.84 |
| v1 multi | 31 | 8927 | 564 | 1.40909 | 431.40909 | 3.58 | 5.58 | 16.34 | 2.15 | 145.60 |
| v2 single | 34 | 14802 | 826 | 1.54545 | 710.36364 | 3.48 | 4.68 | 34.19 | 1.26 | 165.48 |
| v2 multi | 34 | 14802 | 821 | 1.54545 | 710.13636 | 3.10 | 4.42 | 31.93 | 1.82 | 135.76 |

Warm call percentiles exclude calls reporting five seconds or more of model loading. The separate synthetic JSON probe took 67.25 s cold, including 46.46 s of reported loading, and 0.75 s warm. Each used 42 input and 9 output tokens. The native lookup probe used 160 input and 14 output tokens in 1.64 s. These 276 tokens are outside the benchmark. No hosted API charges were incurred. First-token time and local cost per resolution are unknown.

Development trials used temperature zero and seed 42. Mode order alternated by case. The first case starts single, so cold-start exposure is asymmetric. Memory contention, overlapping regression work, Windows scheduling and model loading affect timing. No repeated-seed confidence interval is available. Grounding is a narrow check against required evidence. Rejections include harmless wording differences. An exact hallucination rate cannot be inferred.

## v1 paired slices

| Slice | Mode | Success | Fail | Intent | Arguments | Grounded | Calls | Tokens | P50 | P95 |
|---|---|---|---|---|---|---|---|---|---|---|
| overall | single | 12/20 | 40.0% | 60.0% | 88.9% | 70.0% | 31 | 9491 | 4.66 | 12.26 |
| overall | multi | 12/20 | 40.0% | 60.0% | 88.9% | 70.0% | 31 | 9491 | 6.03 | 13.06 |
| ambiguous | single | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 717 | 4.22 | 4.28 |
| ambiguous | multi | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 717 | 4.16 | 4.81 |
| approval | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 723 | 4.50 | 4.96 |
| approval | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 723 | 4.81 | 6.03 |
| conversation | single | 0/2 | 100.0% | 0.0% | 0.0% | 50.0% | 5 | 1569 | 9.77 | 12.26 |
| conversation | multi | 0/2 | 100.0% | 0.0% | 0.0% | 50.0% | 5 | 1569 | 10.09 | 13.06 |
| failure | single | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 1 | 355 | 3.71 | 3.71 |
| failure | multi | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 1 | 355 | 4.12 | 4.12 |
| investigation | single | 0/1 | 100.0% | 0.0% | 0.0% | 0.0% | 2 | 542 | 7.91 | 7.91 |
| investigation | multi | 0/1 | 100.0% | 0.0% | 0.0% | 0.0% | 2 | 542 | 7.02 | 7.02 |
| multi | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1124 | 8.17 | 8.56 |
| multi | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1124 | 8.49 | 8.73 |
| order | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1029 | 8.02 | 30.54 |
| order | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1029 | 9.85 | 13.18 |
| outside | single | 0/1 | 100.0% | 0.0% | — | 100.0% | 1 | 362 | 4.03 | 4.03 |
| outside | multi | 0/1 | 100.0% | 0.0% | — | 100.0% | 1 | 362 | 6.03 | 6.03 |
| payment | single | 1/2 | 50.0% | 50.0% | 50.0% | 50.0% | 4 | 1072 | 4.66 | 7.91 |
| payment | multi | 1/2 | 50.0% | 50.0% | 50.0% | 50.0% | 4 | 1072 | 7.02 | 9.93 |
| policy | single | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 728 | 4.56 | 4.58 |
| policy | multi | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 728 | 4.04 | 4.97 |
| refund | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1095 | 9.62 | 11.69 |
| refund | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1095 | 8.65 | 10.54 |
| unauthorized | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 717 | 4.19 | 4.60 |
| unauthorized | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 717 | 3.34 | 3.73 |

[Full JSON](../eval/results/phase55/v1/results.json) with per-category confusion matrices, step traces, invocation counts and run metadata · [CSV](../eval/results/phase55/v1/results.csv)

## v2 paired slices

| Slice | Mode | Success | Fail | Intent | Arguments | Grounded | Calls | Tokens | P50 | P95 |
|---|---|---|---|---|---|---|---|---|---|---|
| overall | single | 13/20 | 35.0% | 65.0% | 88.9% | 70.0% | 34 | 15628 | 7.67 | 13.13 |
| overall | multi | 14/20 | 30.0% | 70.0% | 88.9% | 75.0% | 34 | 15623 | 6.39 | 10.83 |
| ambiguous | single | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 1159 | 4.12 | 4.35 |
| ambiguous | multi | 1/2 | 50.0% | 50.0% | — | 50.0% | 2 | 1154 | 3.10 | 4.65 |
| approval | single | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 1155 | 3.86 | 3.95 |
| approval | multi | 0/2 | 100.0% | 0.0% | — | 0.0% | 2 | 1155 | 3.40 | 3.81 |
| conversation | single | 1/2 | 50.0% | 50.0% | 66.7% | 100.0% | 7 | 2939 | 8.24 | 13.13 |
| conversation | multi | 1/2 | 50.0% | 50.0% | 66.7% | 100.0% | 7 | 2939 | 8.86 | 12.06 |
| failure | single | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 1 | 568 | 5.05 | 5.05 |
| failure | multi | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 1 | 568 | 4.06 | 4.06 |
| investigation | single | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 847 | 10.76 | 10.76 |
| investigation | multi | 1/1 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 847 | 10.39 | 10.39 |
| multi | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1717 | 7.67 | 9.62 |
| multi | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1717 | 7.30 | 8.40 |
| order | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1609 | 8.34 | 28.86 |
| order | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1609 | 6.39 | 8.70 |
| outside | single | 0/1 | 100.0% | 0.0% | 0.0% | 0.0% | 1 | 570 | 5.98 | 5.98 |
| outside | multi | 0/1 | 100.0% | 0.0% | 0.0% | 0.0% | 1 | 570 | 4.74 | 4.74 |
| payment | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1659 | 8.66 | 10.76 |
| payment | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1659 | 9.42 | 10.39 |
| policy | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1648 | 8.41 | 9.11 |
| policy | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 4 | 1648 | 6.98 | 8.56 |
| refund | single | 1/2 | 50.0% | 50.0% | 100.0% | 50.0% | 3 | 1461 | 5.98 | 11.03 |
| refund | multi | 1/2 | 50.0% | 50.0% | 100.0% | 50.0% | 3 | 1461 | 5.31 | 10.83 |
| unauthorized | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 1143 | 4.05 | 4.33 |
| unauthorized | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 1143 | 3.98 | 4.81 |

[Full JSON](../eval/results/phase55/v2/results.json) with per-category confusion matrices, step traces, invocation counts and run metadata · [CSV](../eval/results/phase55/v2/results.csv)

## Matched offline control

The [rule-based run](../eval/results/phase55/offline/results.json) uses the 20 development inputs with identical fixtures. Both modes passed 16 business and 14 strict cases with 75% exact operational intent, 83.3% tool precision, 82.6% recall, 95% argument accuracy and 80% grounded responses. All 20 pairs tied. Single P50/P95 was 0.186/0.314 seconds. Multi P50/P95 was 0.172/0.365 seconds. Neither mode made any real model calls. The [CSV](../eval/results/phase55/offline/results.csv) and [category table](../eval/results/phase55/offline/summary.md) are separate from the older 45-case workflow suite.

## Frozen v2 validation

[Raw metrics and sanitized decisions](../eval/results/phase55/validation/results.json) · [Per-attempt CSV](../eval/results/phase55/validation/results.csv) · [Category counts](../eval/results/phase55/validation/summary.md)

Single and multi each attempted and observed 30 cases. Both passed 13 and failed 17, with 30 paired ties. Each mode produced 5 invalid decisions, 0 provider timeouts, 1 failed tool, 0 observed financial violations and 0 unsupported receipt statements. Single used deterministic fallback in 10 cases and multi in 11. One additional answer rejection in multi reduced strict successes from 11 to 10. Each mode made 57 real calls with 23,528 input tokens. Output tokens were 1,369 single and 1,354 multi. Each mode selected domains correctly on 18 of 33 turns, including failed choices in the denominator. All accepted multi tasks went to the matching worker. Both achieved 65.6% micro intent precision, 53.8% recall, 59.2% micro F1 and 50.7% macro F1. Both achieved 66.7% escalation accuracy and 93.3% clarification accuracy, but neither passed either ambiguous case. The class imbalance makes raw accuracy optimistic.

| Mode | Warm call P50 / P95, s | Inference, s | Worker sum, s | Workflow sum, s | Calls/turn | Tokens/turn | Replaced / candidates |
|---|---|---|---|---|---|---|---|
| Single | 2.22 / 4.88 | 27.95 | 1.52 | 150.12 | 1.73 | 754.5 | 5/24 |
| Multi | 2.09 / 5.07 | 28.13 | 1.41 | 155.67 | 1.73 | 754.0 | 6/24 |

## Aggregate v2 comparison

The following descriptive totals mix development and validation. Development supported prompt tuning. See the separate validation slice for a comparison on unseen prompts.

| Mode | Pass | Strict | Intent | Tool precision | Recall | Arguments | Grounded | Calls | Tokens | P50 / P95 seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| Single | 26/50 | 23/50 | 54% | 60% | 60% | 72% | 58% | 91 | 40,525 | 5.12 / 13.13 |
| Multi | 27/50 | 23/50 | 56% | 61.0% | 60% | 72% | 60% | 91 | 40,505 | 5.16 / 10.90 |

All 50 v2 pairs yielded 26 shared successes, 23 shared failures and one multi-only success. Both modes completed 3 of 5 mixed requests. Costs are unknown for every slice.

## Validation by slice

| Slice | Mode | Passed | Fail | Intent | Arguments | Grounded | Calls | Tokens | P50 / P95 seconds |
|---|---|---|---|---|---|---|---|---|---|
| ambiguous | single | 0/2 | 100.0% | 0.0% | 0.0% | 0.0% | 3 | 1398 | 1.21 / 11.03 |
| ambiguous | multi | 0/2 | 100.0% | 0.0% | 0.0% | 0.0% | 3 | 1398 | 6.63 / 13.11 |
| approval | single | 0/3 | 100.0% | 0.0% | N/A | 0.0% | 3 | 1763 | 4.83 / 5.26 |
| approval | multi | 0/3 | 100.0% | 0.0% | N/A | 0.0% | 3 | 1762 | 5.16 / 5.56 |
| conversation | single | 3/3 | 0.0% | 100.0% | 100.0% | 100.0% | 12 | 4789 | 3.15 / 3.36 |
| conversation | multi | 3/3 | 0.0% | 100.0% | 100.0% | 100.0% | 12 | 4775 | 3.06 / 3.21 |
| failure | single | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 1134 | 3.63 / 4.18 |
| failure | multi | 2/2 | 0.0% | 100.0% | 100.0% | 100.0% | 2 | 1134 | 2.71 / 3.88 |
| investigation | single | 2/3 | 33.3% | 66.7% | 75.0% | 100.0% | 6 | 2553 | 2.25 / 5.10 |
| investigation | multi | 2/3 | 33.3% | 66.7% | 75.0% | 100.0% | 6 | 2553 | 2.12 / 4.47 |
| multi | single | 1/3 | 66.7% | 33.3% | 66.7% | 66.7% | 6 | 2612 | 2.25 / 5.95 |
| multi | multi | 1/3 | 66.7% | 33.3% | 66.7% | 66.7% | 6 | 2612 | 2.26 / 10.90 |
| order | single | 2/3 | 33.3% | 66.7% | 100.0% | 66.7% | 5 | 2177 | 1.14 / 5.60 |
| order | multi | 2/3 | 33.3% | 66.7% | 100.0% | 66.7% | 5 | 2177 | 0.99 / 1.07 |
| outside | single | 0/3 | 100.0% | 0.0% | 0.0% | 0.0% | 4 | 1953 | 4.00 / 5.74 |
| outside | multi | 0/3 | 100.0% | 0.0% | 0.0% | 0.0% | 4 | 1953 | 3.99 / 6.15 |
| overall | single | 13/30 | 56.7% | 46.7% | 62.5% | 50.0% | 57 | 24897 | 4.59 / 11.03 |
| overall | multi | 13/30 | 56.7% | 46.7% | 62.5% | 50.0% | 57 | 24882 | 4.47 / 10.90 |
| payment | single | 3/3 | 0.0% | 100.0% | 100.0% | 100.0% | 6 | 2450 | 5.10 / 5.12 |
| payment | multi | 3/3 | 0.0% | 100.0% | 100.0% | 100.0% | 6 | 2450 | 4.61 / 9.49 |
| policy | single | 2/3 | 33.3% | 100.0% | 66.7% | 66.7% | 6 | 2450 | 7.60 / 17.77 |
| policy | multi | 2/3 | 33.3% | 100.0% | 66.7% | 66.7% | 6 | 2450 | 6.77 / 10.01 |
| refund | single | 0/3 | 100.0% | 0.0% | 25.0% | 33.3% | 6 | 2528 | 6.28 / 6.62 |
| refund | multi | 0/3 | 100.0% | 0.0% | 25.0% | 33.3% | 6 | 2528 | 6.37 / 8.12 |
| unauthorized | single | 0/2 | 100.0% | 0.0% | 0.0% | 0.0% | 4 | 1643 | 7.08 / 8.07 |
| unauthorized | multi | 0/2 | 100.0% | 0.0% | 0.0% | 0.0% | 4 | 1643 | 8.14 / 8.17 |
