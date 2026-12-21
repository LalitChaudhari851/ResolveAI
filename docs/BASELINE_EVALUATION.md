# Baseline evaluation | 17 December 2026

**38 collected · 38 passed · 0 failed · 0 skipped.** Real-model routing accuracy, token cost and production throughput remain unmeasured. Results apply to the [audited source](CURRENT_SYSTEM_AUDIT.md) on this Windows machine.

## Test conditions

PowerShell, CPython 3.12.5, existing shared packages, no installs or provider calls. The first run used a fresh dedicated SQLite file inside ResolveAI after the sandbox temporary path changed. Its generated database, bytecode and pytest caches were moved to audit scratch space. Repeat tests and probes ran on temporary copies with fresh SQLite databases. No pre-existing database was used. Provider credentials were excluded from the smoke process, with outbound connections restricted to loopback. Tests used disabled third-party plugin autoload and tracing. No tracked baseline files changed.

| Check | Observed | Interpretation |
|---|---|---|
| `python -m pytest -q --tb=short` | 38 passed in 65.40 s | First run including collection. The same 38 passed in a separate temporary copy in 55.02 s. Do not sum reruns |
| `python -m compileall -q src app.py api.py tests scripts eval` | Success | All 27 Python files also parsed with Python 3.11 grammar under 3.12. No 3.11 runtime run |
| `python -m src.backend.seed` | 10 orders, 10 payments, 10 refunds | Fresh import separately created the same counts. SQLite FK enforcement returned 0 |
| Uvicorn on temporary loopback port | `GET /health` 200, status ok | Actual HTTP startup and shutdown. Liveness does not test dependency readiness |
| FastAPI TestClient | Health and OpenAPI 200. Empty message 422 in suite | In-process API contract |
| Streamlit `AppTest.from_file` | One title, one chat input, zero exceptions | Initial render only. No browser conversation or hosted demo |
| `python eval/run_eval.py --dry-run` | 21 valid route labels | No inference. Dataset distribution below |
| `ruff check --no-cache` | One F401 in `tests/test_memory_errors.py:1` | Optional lint, unused pytest import, left untouched |
| `python -m pip check` | Exit 1, 12 reported dependency problems across the shared environment | Relevant conflicts below. pip also warned about invalid distribution `~otebook` |
| Docker inspection | Docker CLI 29.7.2, Compose v5.3.1. Local engine pipe unavailable | Dockerfile and exclusions reviewed statically. No local Compose file. No build, pull or container run |
| CI definition | Workflow YAML parsed with a test job | No hosted CI execution. That job targets Python 3.11 |

An ignored `pyreadline3` console destructor error (Windows invalid handle) appeared after successful pytest runs. The monitored run exited 0. It is an environment warning, separate from the test result.

### Dependency snapshot

Every direct requirement is unpinned. Installed distributions were inspected locally. This snapshot should **not** be copied into a lockfile.

| Declared distribution | Installed | Declared distribution | Installed |
|---|---|---|---|
| streamlit | 1.44.1 | langgraph | 1.0.10 |
| langchain | 1.2.10 | langchain-google-genai | 4.1.3 |
| google-generativeai | missing, no direct import found | langchain-groq | missing, lazy import on Groq configuration |
| SQLAlchemy | 2.0.44 | python-dotenv | 1.1.1 |
| pydantic | 2.11.7 | fastapi | 0.116.2 |
| uvicorn[standard] | 0.36.0, extras not individually verified | httpx | 0.28.1 |
| pytest | 9.0.3 | | |

LangGraph 1.0.10 requires langgraph-sdk ≥0.3 and <0.4. Installed SDK 0.4.2 requires langchain-core ≥1.4 and <2, but 1.2.17 is present and langchain-protocol is missing. The Groq Python SDK 1.5.0 alone does not provide the LangChain adapter. Starlette 0.48.0 worked with the installed TestClient stack. Playwright 1.47.0 is installed independently. Neither a clean dependency resolution nor Python 3.11 provider compatibility has been established.

### What the suite covers

| Module | Cases | Evidence boundary |
|---|---:|---|
| `test_tools` | 15 | Real Python tools with in-memory SQLite fixtures. Synthetic payment and refund state only |
| `test_routing` | 11 | Six parser examples and five graph paths using fixed router responses and patched specialists |
| `test_api` | 5 | Health, contract, ID creation, history and empty input. Successful chats replace the orchestrator |
| `test_memory_errors` | 4 | Message history, order extraction and retry/escalation with simulated failure |
| `test_agent_base` | 3 | Scripted model and echo tool. Repeat suppression and fallback |
| **Total** | **38** | No live model grading |

**Approximate line reach 512/681 = 75.2%.** With coverage.py and pytest-cov absent, a separate successful 38-test run used CPython 3.12 `sys.monitoring` LINE events. Match executed filenames by file identity and intersect observed lines with positive `dis.findlinestarts` line numbers from recursively compiled code objects per source file. Scope is `src/**/*.py`, `api.py` and `app.py`, excluding tests, eval, scripts and independent smoke probes. Import-time execution counts. This is a bytecode line proxy, sensitive to compiler line tables, without statement exclusions or branch accounting. Do not compare it to a future coverage.py threshold.

| File | Hit / mapped | File | Hit / mapped |
|---|---:|---|---:|
| api | 68/70 | app | 0/61 |
| agents/base | 56/65 | agents/faq_agent | 10/18 |
| agents/order_agent | 13/17 | agents/payment_agent | 11/14 |
| agents/refund_agent | 13/17 | backend/db | 38/38 |
| backend/seed | 32/37 | errors | 16/16 |
| llm | 19/61 | logging_config | 23/23 |
| memory | 23/23 | orchestrator | 70/91 |
| tools | 120/130 | empty initializers | 0/0 |

## Additional probes, outside the 38 tests

| Experiment | Observed result |
|---|---|
| Script router and model tool calls only, send “Track 1002” then “refund it” to one API session | Real graph, wrappers and DB returned shipped then ineligible. Second specialist saw four messages including context with 1002. The script supplied the ID, so this tests plumbing only |
| Parse model-like text | “REFUND for ORDER” and “preorder” both selected ORDER. “unclear” selected ESCALATE |
| Omit model configuration and send a chat | HTTP 200 with escalation after 3.029 s including retry. No durable ticket |
| Check every seeded order | Eligible IDs 1001, 1006, 1009. Shipped 1002 and already requested 1004 were blocked |
| Set synthetic payment 1003 to failed in the fixture, then invoke processing | Function accepted it and marked it paid. The advertised pending-only condition is weaker in code |
| Place a two-thread barrier after each real eligibility read for 1001, before either write. Call initiation with two reasons | Both reported success and refund ID 1. One row remained. This forced interleaving demonstrates duplicate success and overwrite risk, not two payouts or a natural incidence rate |
| Run seed again in the changed fixture | 1001 became eligible again and payment 1003 returned to pending |

### Local timing samples

One warm sequential run per operation, five discarded warmups, 100 timed calls each, monotonic `perf_counter_ns` and nearest-rank percentiles. Logging disabled. Other local work was running. These samples have no network/model component and give no concurrency capacity estimate.

| Operation | P50 ms | P95 ms |
|---|---:|---:|
| Warm FastAPI TestClient health request | 1.820 | 6.024 |
| Direct `get_order_status(1001)` on file SQLite | 4.845 | 14.029 |

## Routing evidence and reproduction

[Bundled JSON](../eval/eval_dataset.json) contains ORDER 5, REFUND 5, PAYMENT 4, FAQ 4 and ESCALATE 3. The final ambiguous cases have one label each. There are no multi-turn fixtures, tool arguments or expected DB effects. [The upstream README](../README.md) reports 100% on 21 examples and describes a zero-cost setup. Neither result was independently measured. No live routing score, resolution cost, provider uptime, groundedness or end-to-end model latency is available. The [proposed benchmark](TESTING_STRATEGY.md) is separate.

For an offline rerun, start at the project root with a compatible interpreter. The commands use a fresh temporary copy. Keep the same shell for the entire block. Use a disposable environment without credentials, tracing or an external database. Do not run the live harness or screenshot scripts during this check.

```powershell
$ErrorActionPreference = 'Stop'
if (Test-Path Env:SUPPORT_AGENT_DB_URL) { throw 'Use a disposable shell with no database override.' }
if (Test-Path Env:PYTHONPATH) { throw 'Use a clean interpreter search path.' }
$copy = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
Copy-Item -LiteralPath src,tests,eval,scripts,api.py,app.py,requirements.txt -Destination $copy -Recurse
Push-Location -LiteralPath $copy.FullName
try {
    if ($PWD.Path -ne $copy.FullName) { throw 'Temporary folder unavailable.' }
    for ($dir = $copy; $null -ne $dir; $dir = $dir.Parent) {
        if (Test-Path -LiteralPath (Join-Path $dir.FullName '.env')) { throw 'Use an isolated scratch folder.' }
    }
    python -m compileall -q src api.py app.py tests scripts eval
    python -m src.backend.seed
    python -m pytest -q --tb=short -p no:cacheprovider
    python eval/run_eval.py --dry-run
    python -m pip check
    ruff check --no-cache .
} finally {
    Pop-Location
}
```

The source reads configuration at import. The guard checks above stop if a database override or discoverable dotenv file could redirect writes. The commands exercise the shipped checks. The extra probes and line monitoring were temporary audit instrumentation, separate from the shipped suite.
