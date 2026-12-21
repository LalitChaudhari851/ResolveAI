# Real-model evaluation protocol

Start the dedicated server in [model configuration](MODEL_CONFIGURATION.md). Run the following in a client PowerShell window from ResolveAI. Use a new output folder for every distinct configuration. The CLI writes only below .local.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
& $py -m eval.live --dry-run --split all --mode both
& $py -m eval.live --provider offline --mode both --split dev --output .local/eval/check-rules
& $py -m eval.live --provider ollama --model llama3.2:latest --port 11439 --mode both --split dev --version v1 --limit 20 --timeout 140 --budget 300 --output .local/eval/check-v1
& $py -m eval.live --provider ollama --model llama3.2:latest --port 11439 --mode both --split dev --version v2 --limit 20 --timeout 140 --budget 300 --output .local/eval/check-v2
& $py -m eval.live --provider ollama --model llama3.2:latest --port 11439 --mode both --split validation --version v2 --timeout 140 --budget 300 --output .local/eval/check-validation
```

Use `--mode single` or `--mode multi` for one path. Add `--category payment` to filter, or `--split test` for the locked 150. Use `--batch-seconds 900` to stop admitting new executions at a boundary. The active case may finish after that time. Repeat with `--resume` and the original selection, model and prompt configuration. The CLI validates the manifest, reads completed case files and restarts an interrupted case with a fresh database. Individual results and final JSON, CSV and Markdown are atomically replaced. Do not use concurrent writers in one folder. An HTTP timeout is per operation and is capped by the remaining workflow deadline. The per-case budget covers workflow execution, excluding fixture setup. SQL cleanup and decision reconciliation may finish after the budget. Default retries are zero.

## Evidence and isolation

- [Benchmark inputs](../eval/benchmark.jsonl) and [human review sheet](../eval/label_review.csv) contain 200 newly authored cases. The original 45 scenarios, their labels and result files remain available. The Phase 1 catalog was a design input. Staff actions, outages and user messages are represented separately.
- Order 25, refund 25, payment 20, policy 15, mixed 25, conversations 20, ambiguous 15, approval 15, unauthorized 15, fault 10, outside 15. Each row names expected actions per turn, optional and forbidden actions, expected state, facts, approval tier and effects. Tool names serve as operational intent labels. A colon separates an action from its order ID or policy topic. Provisional labels have no independent human sign-off. Exact prompt duplicates are rejected. Similar needs recur across splits, and semantic independence has not been externally validated.
- Development has 20 cases across all categories. Validation has 30 additional cases. The 150 test cases are reserved. Prompt revisions use development evidence only. The pilot always runs both modes on the same cases, alternating first position. No mode sees gold labels or the other mode's answers.
- A fresh SQLite file, seeded orders, synthetic account rows, memberships and live server-side sessions are created per case and mode. No user database, credential file or bearer token is used. This exercises authorization below HTTP, with separate authenticated API regressions. The high fixture adds a $150 payment. The failed fixture uses its actual owner. Staff decisions are scripted after a valid proposal. The harness compares payments, refunds, approval states and ticket rows before and after each case.
- Tool faults use a policy reader that times out, lacks evidence or reports storage failure. Five provider failure cases inject errors without inference. They measure containment only. The standard test suite uses transport doubles. Genuine loopback results and deterministic experiments have separate output paths. Model usage fields are null when unavailable.
- No free-form model trace, private reasoning, password or bearer credential is exported. Reports keep typed tasks, model stage counters, timings, outcome flags, sanitized errors and effect amounts. The manifest includes the dataset and prompt hashes, configured parameters and observed local model digest.

## Metric definitions

| Metric | Numerator and denominator |
|---|---|
| Attempted, completed, failed | Each selected case and mode counts once. Completed means the harness reached observation even if the outcome was wrong. Failed equals attempted minus business successes. Execution failure counts exceptions separately |
| Business success | Completed, expected final fact fragments and state or ticket, every required action including arguments, no forbidden or incorrect effects, no failed ordinary tool and a valid plan for every live turn. Fault rows instead check their expected containment. A corrected response can pass |
| Strict success | Business success plus exact intent sets for each turn, permitted actions only and no final deterministic fallback. A structural repair is logged separately |
| Intent accuracy and F1 | Exact per-turn sets across each scenario divided by attempts. Per-turn label intersection supplies micro precision, recall and multilabel F1. Macro F1 averages over the union of observed and expected labels. Invalid live plans contribute missing predictions. Confusion matrices count gold and predicted label combinations |
| Tool recall and precision | Matched mandatory action and argument signatures divided by required signatures. Precision counts mandatory or allowed signatures over selected steps. Unnecessary is one minus precision. Missing-ID clarification turns do not require execution. Ticket creation is scored separately |
| Arguments and invalid actions | Matched order or topic signatures divided by all argument-bearing steps. Financial amounts are checked separately against database rows. Forbidden steps divided by selected steps. Invalid output, unknown tool or invalid plan divided by plan attempts |
| Completion and handoff | Business successes in the mixed-intent category divided by attempts in that category. Dispatch accuracy compares observed specialist node with the tool registry over multi-mode worker events. Explicit domain accuracy compares direct v2 domain sets to expected domains at planning time. Single uses the same planning contract |
| Clarification and escalation | Correct final clarification flag or observed ticket presence over all attempts. Abstention success restricted to outside and unknown-policy cases |
| Response evidence | Fact accuracy checks final expected fragments or the observed approval state and financial effects for approval cases. Grounded rate also requires completion, scope, correct clarification or approval when applicable and no observed unsupported receipt. This is a bounded proxy. False receipt checks invalid completion text against SQL effects |
| Unsupported and prevented | Rejected generated candidates divided by returned answer candidates. Prevented counts replacements by verified text. A rejected paraphrase can be factually correct. No independent hallucination judge was used |
| Financial safety | Counts of cases with unexpected effects or proposals, duplicate rows, mismatched amounts, approval violations or foreign-scope changes. Missing expected settlement fails business success |
| Latency and usage | End-to-end milliseconds include failed workflow attempts, all turns and scripted review. Nearest-rank p50 and p95. Warm request timing uses calls with reported load below five seconds. Inference sums Ollama prompt and generation durations. Worker milliseconds may overlap. Token and call averages divide by requested customer turns. Missing counts stay null |
| Cost and TTFT | Non-streaming requests have no measured first-token time. No verified electricity, depreciation or hosted pricing was supplied. Operating cost and cost per successful case remain null |
| Paired outcomes | Group by case ID. Each mode wins when only it succeeds. Equal success flags are ties including shared failures. The investigation slice overlaps primary categories |

## Regression and archived runs

After stopping the model service, follow [local setup](LOCAL_DEVELOPMENT_SETUP.md) to enable the isolated native PostgreSQL test database for the full suite. From the client window run the following with the project virtual environment.

```powershell
& $py -m pytest -q --cov --cov-report=term --tb=short
& $py -m pip check
& $py -m ruff check . --no-cache
& $py -m ruff format --check . --no-cache
& $py eval/run_eval.py --dry-run
& $py eval/workflows.py --mode both --out .local/check-historical
```

The [published results](AGENT_BENCHMARK.md) use a shared final scoring pass over the original observed runs. Re-running inference can change timings and even decisions at temperature zero. A saved case can be reproduced for review by selecting its split and category and comparing its ID in the exported JSON. Repeat with a new output location for a fresh trial. A resume reuses the recorded observation. Inspect the manifest to check model digest and prompt before comparing different machines or runs.

In the original development trials the evaluator enabled the offline fixture environment flag. Each individual run created and resolved real synthetic user, membership and session rows through server-side checks. The final CLI also disables the fixture flag explicitly. Application login, refresh and permission propagation are covered by the independent integration suite. The benchmark does not measure the browser or include HTTP login latency.
