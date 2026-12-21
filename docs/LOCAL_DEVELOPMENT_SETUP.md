# Local development on Windows

For the new React interface see [dashboard setup](FRONTEND_SETUP.md). It uses a separate store and does not require the Phase 6 demo commands below.

Use PowerShell in ResolveAI, the existing Python 3.12 environment and **isolated synthetic data only**. The UI makes server-side requests to one loopback API. There is no need for a second backend or a role-specific UI. Stop any old demo listeners you own first or choose a different pair of free ports. Keep both ports private.

## Phase 6 isolated demonstration

Use the existing environment and install the [pinned dependencies](#dependencies) if needed. In the first PowerShell terminal run the following. A fresh filename prevents accidental changes to existing stores. The smaller seed makes the headphones a unique match. Enter four different private passphrases at bootstrap. The API starts and closes its own MCP worker. No manual MCP command or public port is required.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_ENV = 'local'
$env:RESOLVE_PROVIDER = 'offline'
$env:RESOLVE_AGENT_MODE = 'multi'
$env:RESOLVE_KNOWLEDGE_PROVIDER = 'synthetic'
$env:RESOLVE_TOOL_TRANSPORT = 'mcp'
$env:RESOLVE_DATABASE_URL = 'sqlite:///resolveai_phase6_demo.db'
if (Test-Path -LiteralPath '.\resolveai_phase6_demo.db') { throw 'Choose a fresh demo filename or reuse only the server command in a configured shell' }
$env:RESOLVE_JWT_SECRET = (& $py -c "import secrets; print(secrets.token_urlsafe(48))")
& $py -m alembic upgrade head
if ($LASTEXITCODE) { throw 'Migration failed' }
& $py -m src.backend.seed --customers 6 --orders 14
if ($LASTEXITCODE) { throw 'Seed failed' }
$env:RESOLVE_ALLOW_BOOTSTRAP = '1'
try { & $py -m src.backend.bootstrap } finally { Remove-Item Env:RESOLVE_ALLOW_BOOTSTRAP }
if ($LASTEXITCODE) { throw 'Account setup failed' }
& $py -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

In a second terminal start the browser interface.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
$env:RESOLVE_API_PORT = '8000'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

Open [the local UI](http://127.0.0.1:8501). For subsequent starts in the same shells reuse just the two server commands. For another shell restore the same connection and configuration. Use a fresh signing secret if the old one is unavailable and sign in again. Existing refresh sessions persist independently.

For ordinary operation select local_faq and direct. Restart the API when changing either option. Use [the service guide](TRUSTRAG_INTEGRATION.md) only with a separately verified isolated local service. See [the demonstrations](DEMO_SCENARIOS.md) and [the measured comparison](MCP_BENCHMARK.md).

### Local checks

Use fresh output filenames. Run the PostgreSQL suite separately using the existing instructions below.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_PROVIDER = 'offline'
$env:RESOLVE_KNOWLEDGE_PROVIDER = 'local_faq'
$env:RESOLVE_TOOL_TRANSPORT = 'direct'
& $py -m pytest tests/unit/test_knowledge.py tests/integration/test_protocol.py -m 'not postgres' -q
& $py -m eval.knowledge --output .local/knowledge-review.json
& $py -m eval.mcp_benchmark --output .local/transport-review.json
& $py eval/workflows.py --mode both --out .local/history-review
& $py -m eval.compare --baseline eval/results/phase56/offline-dev/results.json eval/results/phase56/offline-validation/results.json --candidate eval/results/phase56/hybrid-dev/results.json eval/results/phase56/hybrid-validation/results.json --out .local/gate-review.json
& $py -m pip check
& $py -m ruff check . --no-cache
& $py -m ruff format --check . --no-cache
```

## Optional Phase 5.6 routing

Follow the [dedicated model setup](MODEL_CONFIGURATION.md) for a loopback-only Ollama process. Keep the signing key and isolated database setup in the API terminal. Before starting Uvicorn there, opt in with the following. The benchmark runs separately from the app. See the [regression commands](REGRESSION_GATE.md).

```powershell
$env:RESOLVE_PROVIDER = 'ollama'
$env:OLLAMA_MODEL = 'llama3.2:latest'
$env:RESOLVE_LLM_PORT = '11439'
$env:RESOLVE_INFERENCE = 'hybrid'
$env:RESOLVE_LLM_TIMEOUT = '140'
$env:RESOLVE_MAX_SECONDS = '300'
$env:RESOLVE_LLM_RETRIES = '0'
```

For supervised v3, set RESOLVE_INFERENCE to supervised and RESOLVE_LLM_VERSION to v3. For normal demonstrations use RESOLVE_PROVIDER offline. The mode defaults have not changed.

## Optional local language experiments

Keep the API offline for normal refund demonstrations. For an isolated benchmark, follow [model setup](MODEL_CONFIGURATION.md) and [evaluation commands](REAL_MODEL_EVALUATION.md). The harness creates its own synthetic SQLite files. It needs no web server, signing key or development database. Run heavy PostgreSQL tests and model trials sequentially on memory-constrained machines.

## Dependencies

The existing environment already contains the Phase 5 libraries. On another local installation with an existing virtual environment, use the pinned Windows x64 dependencies.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt -c constraints.txt
& $py -m pip check
```

## Terminal 1 · API and first use

Choose an unused project-local database filename for a new demo. Reuse it only for your own synthetic workspace. The seed command skips nonempty stores. Bootstrap skips existing logins. Enter four different passphrases at the private prompts. Use at least 15 characters, eight distinct characters and exclude each email local part. Keep passwords in a private password manager. The assignment captures a generated secret without displaying it. Keep it out of source files and transcripts.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_ENV = 'local'
$env:RESOLVE_PROVIDER = 'offline'
$env:RESOLVE_AGENT_MODE = 'multi'
$env:RESOLVE_DATABASE_URL = 'sqlite:///resolveai_phase5_demo.db'
$env:RESOLVE_JWT_SECRET = (& $py -c "import secrets; print(secrets.token_urlsafe(48))")
& $py -m alembic upgrade head
if ($LASTEXITCODE) { throw 'Migration failed' }
& $py -m alembic check
if ($LASTEXITCODE) { throw 'Schema check failed' }
& $py -m src.backend.seed
if ($LASTEXITCODE) { throw 'Seed failed' }
$env:RESOLVE_ALLOW_BOOTSTRAP = '1'
try { & $py -m src.backend.bootstrap } finally { Remove-Item Env:RESOLVE_ALLOW_BOOTSTRAP }
if ($LASTEXITCODE) { throw 'Account setup failed' }
& $py -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

For subsequent starts in the same shell, only the Uvicorn line is needed. A new signing key invalidates old access JWTs. Refresh sessions persist independently. Use logout everywhere before rotating a key if sessions should end too. If a different service owns 8000, change both the API port and RESOLVE_API_PORT below. No dotenv file needs editing. Do not pass a passphrase on the command line.

## Terminal 2 · one Streamlit server

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
$env:RESOLVE_API_PORT = '8000'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

Open [Streamlit](http://127.0.0.1:8501), [readiness](http://127.0.0.1:8000/ready) or the [local API schema](http://127.0.0.1:8000/docs). Follow the [account demonstration](DEMO_SCENARIOS.md). Sign out before closing each browser. Stop your servers with Ctrl+C. Close the API terminal to discard the process environment.

## PostgreSQL or an upgrade from Phase 4

For development, use an isolated, empty PostgreSQL 17 database and a dedicated local account with schema ownership. Replace the SQLite URL assignment above with the block below. The user supplies the password privately. Never select the automated test database here.

```powershell
$credential = Get-Credential -Message 'Local ResolveAI development database'
$env:PGPASSWORD = $credential.GetNetworkCredential().Password
$name = [Uri]::EscapeDataString($credential.UserName)
$env:RESOLVE_DATABASE_URL = "postgresql+psycopg://$name@127.0.0.1:5432/resolveai_dev"
```

For existing data, stop writers, take a consistent backup and test a separate copy. Finish outstanding Phase 4 decisions and reconcile committed effects under the previous version before cutover. Select only the copy. Run `& $py -m alembic current`, `& $py -m alembic upgrade head`, `& $py -m alembic check` and `& $py -m alembic current`. Confirm head 0004 and compare existing row counts and receipt IDs. This additive revision creates no accounts. Skip the seed and bootstrap on preserved historical data unless it is specifically a disposable demo. Existing customers must be linked explicitly. Legacy proposals cannot be granted authenticated authority. Retain them for inspection, allow expiry and request fresh reviews when appropriate. An old unfinished checkpoint without a user binding cannot be adopted. Roll back by restoring the verified snapshot and reconciling any intervening effects. Downgrade drops identity history and is for disposable tests only.

## Regression and evaluation

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
& $py -m pytest -q -m 'not postgres'
& $py -m ruff check .
& $py -m ruff format --check .
& $py eval/run_eval.py --dry-run
& $py eval/workflows.py --mode both --out .local/recheck
```

This workstation already has an isolated test cluster. Use a separate PowerShell terminal in ResolveAI. Confirm it is stopped before starting it. The test harness creates and drops only its own randomized schemas in resolveai_test. Do not stop a cluster already in use. The following full suite includes PostgreSQL, SQLite, concurrency, migration checks and AppTest.

```powershell
$py = '.\.venv\Scripts\python.exe'
$bin = 'C:\Program Files\PostgreSQL\17\bin'
$data = (Resolve-Path .local/pg17).Path
$env:PGPASSWORD = (Get-Content .local/pgpw -Raw).Trim()
$env:RESOLVE_TEST_DATABASE_URL = 'postgresql+psycopg://resolve_test@127.0.0.1:56547/resolveai_test'
& "$bin\pg_ctl.exe" -D $data -l "$PWD\.local\pg.log" -o "-h 127.0.0.1 -p 56547 -c max_connections=40 -c shared_buffers=16MB" -w start
if ($LASTEXITCODE) { throw 'Could not start the dedicated test cluster' }
try {
    & $py -m pytest -q --cov --cov-report=json:.local/recheck.json --junitxml=.local/recheck.xml
} finally {
    & "$bin\pg_ctl.exe" -D $data -m fast -w stop
    Remove-Item Env:PGPASSWORD
    Remove-Item Env:RESOLVE_TEST_DATABASE_URL
}
```

Use `-m postgres` to select only PostgreSQL variants. Missing RESOLVE_TEST_DATABASE_URL skips those variants. Never infer row-lock guarantees from SQLite. See [settings and bootstrap](AUTHENTICATION.md), [sessions](SESSION_MANAGEMENT.md) and the [implementation report](PHASE_5_IMPLEMENTATION_REPORT.md).
