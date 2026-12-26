# Run the React dashboard on Windows

Use the existing ResolveAI Python 3.12 environment, Node 22.19 and npm 10.9. Open two PowerShell windows. The startup script uses the project virtual environment and a dedicated synthetic SQLite database. No model server is required.

## First terminal

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -c constraints.txt
.\scripts\dashboard.ps1 -Service api -Initialize -TicketHistory
```

The optional -TicketHistory switch adds 54 reproducible synthetic tickets for another customer in the same tenant. Repeating it skips existing fixture references. It never inserts approval decisions, financial effects or usage metrics. Set four different private passphrases at the prompts. Use at least 15 characters and eight distinct characters, excluding each account name. Initialization refuses to overwrite `.local/workspace.db`. If account setup was interrupted after seeding, retry with `.\scripts\dashboard.ps1 -Service api -Bootstrap`. On subsequent starts run `.\scripts\dashboard.ps1 -Service api`. Sessions with valid refresh credentials can rotate after restart.

For an existing workspace from an earlier phase, stop the API, back up the workspace and run the following commands before restarting. The launcher persists its local signing key across starts. Keep it private.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
if (!(Test-Path -LiteralPath .local/workspace.db)) { throw 'Use first-time initialization instead.' }
$env:PYTHON_DOTENV_DISABLED='1'
$env:RESOLVE_DATABASE_URL='sqlite:///.local/workspace.db'
.\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE) { throw 'Migration failed' }
.\scripts\dashboard.ps1 -Service api
```

## Second terminal

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
.\scripts\dashboard.ps1 -Service web
```

Visit [ResolveAI](http://127.0.0.1:5173) using that exact numeric hostname. The proxy forwards /api to port 8000. No CORS wildcard is needed. Use workspace 1 and customer@resolve.test, support@resolve.test, manager@resolve.test or administrator@resolve.test. Use separate browser profiles for different roles. Sign out and press Ctrl+C in each terminal to stop.

Optional Streamlit in a third terminal uses the same API.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$env:PYTHON_DOTENV_DISABLED='1'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS='false'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

## Verification

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI\frontend'
npm.cmd ci --ignore-scripts
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run e2e
```

The browser suite uses installed Chrome or Edge on Windows, a temporary migrated database, one-time randomly generated credentials, and isolated loopback ports 8193 and 5193. It captures synthetic screenshots under docs/screenshots. The test-only persistence check is registered by scripts/dashboard_test.py exclusively. The development server is intended for local use.

## Local verification and recovery

This launcher uses a new synthetic .local/workspace.db and leaves the earlier dashboard.db untouched. Initialize it once with the command above. The outbox is enabled only in local mode with RESOLVE_SIGNUP_TENANT set by the server. Use Create customer account or Forgot password, then in a private PowerShell window at the project root run

```powershell
.\scripts\dashboard.ps1 -Service outbox
```

Enter the demo email and paste the code into the app. Set your password at verification. Codes expire in 20 minutes and are replaced on reissue. Only the local CLI can derive codes from the private signing key. Use synthetic addresses. The mailbox simulates delivery and provides no proof of real mailbox ownership.

Managers and administrators manage workspace articles in Knowledge Base. Import UTF-8 text or Markdown. Each edit saves a draft, keeping the last published version visible until publication or archive. The reader displays plain text. These articles never alter financial policy or enter prompts automatically.

## Workspace updates

Upgrade the workspace schema to head before using the new dashboard. Notification history is the latest 50 visible approval transitions and ticket escalations. The bell polls every 30 seconds and on open. Following a link marks that update read for the current membership. No ticket or decision text is included. Expiry appears when the existing expiry operation processes the request.

Customers can use the pencil in a conversation to rename or remove it from history. Removal preserves operational records, receipts and outstanding reviews. In-flight turns must finish first.

The dashboard posts the same request ID and body to /chat/stream as /chat. Newline-delimited JSON reports real stages while the workflow runs. Only the verified final reply is split into text deltas. A result frame completes the turn. After headers, failures use a terminal error frame with status. Retry retains the request ID.
