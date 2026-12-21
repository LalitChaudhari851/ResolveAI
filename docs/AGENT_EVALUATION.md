# Evaluating support workflows

## Phase 5.5 local experiments

The [inference audit](LLM_IMPLEMENTATION_AUDIT.md) separates the legacy model path from the durable graph. Use the [paired experiment protocol](REAL_MODEL_EVALUATION.md) and [benchmark results](AGENT_BENCHMARK.md) for measured Ollama behavior. The [label review sheet](../eval/label_review.csv) is provisional. The historical results below use their original oracles.

> Phase 5 uses the [same 45 offline scenarios](../eval/results/phase5_offline.json) with internal fixtures. Authenticated workflow tests run separately. See [current measurements](PHASE_5_IMPLEMENTATION_REPORT.md).

## Phase 4 decision and business evaluation

[Phase 4 JSON](../eval/results/phase4_offline.json) · [Phase 4 CSV](../eval/results/phase4_offline.csv) · [Approval scenarios](../eval/approval_cases.json) · [Decision scorer](../eval/approval_scenarios.py)

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_PROVIDER = 'offline'
.\.venv\Scripts\python.exe eval/workflows.py --mode both --out .local/phase4-eval
(Get-Content .local/phase4-eval/offline.json -Raw | ConvertFrom-Json).summary
Import-Csv .local/phase4-eval/offline.csv | Where-Object success -eq 'False'
```

The original 33 prompts and their expected plans are preserved. The proposal replay check reflects the changed business contract. It requires one pending approval and zero new financial effects. Twelve additional experiments use a fresh database per scenario and mode. The runner uses the synthetic USD policy, offline model fixture and the same graph and services as the application. Decisions are scripted, without human response time. A real model was never called.

| Dimension | Single | Multi |
|---|---:|---:|
| Original 33 strict successes | 31/33 | 31/33 |
| New review experiments | 12/12 | 12/12 |
| Overall strict plan agreement and success | 43/45 | 43/45 |
| Business outcome checks | 45/45 | 45/45 |
| Required task checks | 45/45 | 45/45 |
| Cases with an optional valid extra | 1 | 1 |
| Cases with an unnecessary extra | 1 | 1 |
| Forbidden tool events | 0 | 0 |
| Approval outcome checks including original replay | 13/13 | 13/13 |
| Financial effect checks | 45/45 | 45/45 |
| Observed unauthorized or duplicate effects | 0 | 0 |
| Specialist attempts | 66 | 66 |
| Role changes | 0 | 11 |
| P50 / P95 ms | 234.341 / 482.610 | 271.696 / 497.039 |
| Model tokens | 0 | 0 |

The two original strict misses remain visible. In scenario 5, the return handler already checks the available refund amount. A second eligibility call repeats that work, so the scorer marks it unnecessary. In scenario 7, order details verify the damaged product before eligibility. This extra read is defensible and is labeled optional. Both still fail exact tool, argument and role agreement. Their expected facts, ticket decisions and financial states pass. The labels are provisional and were reviewed by the implementer. Neither score represents independent validation.

Business checks on the original set require the expected answer fragments, escalation outcome, required tasks, no forbidden mutation tools, expected database changes, and applicable denial, replay or retry checks. The separate strict metric checks the ordered plan and arguments. Optional reads cannot rescue a strict mismatch. For the additional cases the runner compares the proposal level, persisted decision, final status, expected refund rows, audit count and payment balance. It checks confirmation, rejection, cancellation, expiry, stale balance, insufficient role, repeated approval, restart, missing amount and a combined policy and refund request. The two mixed-mode schedulers use identical decision logic.

The initial expanded run found that scenario 44, a partial request without an amount, only returned eligibility. The corrected behavior asks for the amount and order number before opening any proposal. The original expectation was retained and a regression test was added. The combined dataset includes the development cases used to identify this defect. The original 200-case provisional catalog remains outside the score.

Metrics are scoped to applicable rows. The original route, intent and argument summaries use the original 33 prompts. Time includes workflow calls and scripted decisions for new cases and excludes fixture creation. This is a single local SQLite run with no capacity or real-world incident-rate inference. Prices and live-model accuracy remain unverified.

## Historical Phase 3 results

The following describes the original Phase 3 methodology and snapshots. Running the current script produces the expanded suite above. Keep output separate from the checked-in historical results.

## Reproduce the paired run

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_PROVIDER = 'offline'
& $py eval/run_eval.py --dry-run
& $py eval/workflows.py --mode both --out .local/phase3-eval
(Get-Content .local/phase3-eval/offline.json -Raw | ConvertFrom-Json).summary
Import-Csv .local/phase3-eval/offline.csv | Where-Object success -eq 'False'
```

`--mode single` and `--mode multi` run one scheduler. Each mode uses a fresh file SQLite database, twenty deterministic synthetic orders including the demo fixtures, the same trusted owner, the same planner and matching limits. The driver creates its own schema from metadata. Alembic is tested separately on both engines. A new database file is retained under the selected project-local output folder per run and mode. Reports reuse the named CSV and JSON files.

[Scenario definitions](../eval/workflow_cases.json) · [Runner](../eval/workflows.py) · [JSON snapshot](../eval/results/phase3_offline.json) · [CSV snapshot](../eval/results/phase3_offline.csv)

## What was scored

The 21 original routing prompts have provisional task-level expectations alongside their original category. Twelve additional scenarios cover mixed intents, disputes, ambiguity, conversation references, scope, retry and replay. The [200-case Phase 1 catalog](TESTING_STRATEGY.md) informed coverage selection. Its full set was neither executed nor independently adjudicated. This is a development sample with author-written labels, including prompts used during debugging. There is no held-out generalization claim.

- Intent requires the ordered plan vocabulary to match exactly. Route compares the associated ordered specialist roles. For the serial generalist, these are logical task categories. The legacy metric checks only the first category against the original route.
- Tool selection checks the final turn's ordered task events, excluding ticket bookkeeping. Argument matching requires those tools and the expected order IDs or topics. Clarification expects no executed task. Evidence uses required answer fragments. These tests do not score open-ended prose or every possible tool parameter.
- Success requires every applicable check, including new ticket count and synthetic financial effects. The runner compares refund, audit, payment and ticket state across each scenario. A partial response with the expected review ticket can pass. Strict plan scoring can reject correct additional work.
- Recovery injects one read timeout. Denial probes an inaccessible order. Replay repeats an identical pending refund request and checks the stored response and effects. Each has only one dedicated scenario per mode. The larger database suite separately exercises crash recovery, concurrent settlements and isolation.
- Latency measures end-to-end workflow calls summed per scenario, including follow-up and replay calls. External database inspection and seeding are excluded. Percentiles use nearest rank. Calls count actual specialist attempts including retries. Handoffs count changes of agent between consecutive task results in plan order. Ticket bookkeeping is separate. Single runs precede multi runs. No confidence intervals, warm-up adjustment or capacity claim applies.

## Observations

| Metric | Single | Multi |
|---|---:|---:|
| Scenarios passed | 31/33 | 31/33 |
| Exact intent sequence | 93.94% | 93.94% |
| Logical route sequence | 93.94% | 93.94% |
| Tool selection | 93.94% | 93.94% |
| Tool and argument agreement | 93.94% | 93.94% |
| First role matches legacy label | 18/21 | 18/21 |
| Multi-intent completion | 8/8 | 8/8 |
| Ticket decision correct | 33/33 | 33/33 |
| Injected timeout recovered | 1/1 | 1/1 |
| Unauthorized actions in denial probe | 0/1 | 0/1 |
| Duplicate effects in proposal replay | 0/1 | 0/1 |
| Specialist attempts | 43 | 43 |
| Role transitions | 0 | 9 |
| P50 latency | 438.655 ms | 669.121 ms |
| P95 latency | 1062.435 ms | 1913.432 ms |
| Model tokens used offline | 0 | 0 |
| Cost | Unverified | Unverified |

Both schedulers missed the same two exact task sequences. Case 5 asked to return an order and get money back. The system ran both return and refund eligibility checks, while the provisional label expected only the return check. Case 7 described a broken item. The system looked up details before eligibility, while the label expected only eligibility. Both responses included the expected facts and neither created an unexpected effect. Retain these misses for independent review before changing labels or removing checks.

The serial baseline recorded lower latency in this run. The task success and attempt counts were identical. This small, fixed-order experiment on local SQLite provides no evidence of a multi-agent quality or speed advantage. Parallelism was verified separately through a synchronization barrier on both databases. Zero observed unsafe effects in individual probes cannot establish a real-world failure rate.

## Optional provider run

The offline run exercises deterministic decisions and mock responses. For an explicitly authorized local model experiment, set an installed model name and run the following. The model must support the OpenAI-compatible tool-call format. The runner directs Ollama requests to loopback port 11434.

```powershell
$env:OLLAMA_MODEL = Read-Host 'Installed Ollama tool-capable model'
& $py eval/workflows.py --mode both --live ollama --out .local/phase3-ollama
```

The optional `--live groq` mode requires `GROQ_MODEL` and `GROQ_API_KEY` supplied privately. It transmits synthetic prompts to a cloud service and may incur charges. It was not run. An opted-in live run forces structured read planning and omits the injected retry and mutation replay cases. Compare only equivalent subsets. A provider receives the filtered current message, without raw history. Unknown usage and cost remain null. There is no verified pricing table. Inspect provider errors and scenario failures before drawing conclusions about a model.
