param([ValidateSet('api','web','outbox')][string]$Service='api',[switch]$Initialize,[switch]$TicketHistory,[switch]$Bootstrap)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED='1'
$env:LANGSMITH_TRACING='false'
$env:LANGCHAIN_TRACING_V2='false'
$env:RESOLVE_API_PORT='8000'
if ($Service -eq 'web') {
    Set-Location -LiteralPath frontend
    $env:npm_config_cache = Join-Path (Split-Path -Parent $PWD.Path) '.local\npm-cache'
    if (-not (Test-Path -LiteralPath node_modules)) {
        npm.cmd ci --ignore-scripts
        if ($LASTEXITCODE) {throw 'Frontend install failed'}
    }
    npm.cmd run dev
    exit $LASTEXITCODE
}
$env:RESOLVE_ENV='local'
$env:RESOLVE_SIGNUP_TENANT='1'
$env:RESOLVE_DATABASE_URL='sqlite:///.local/workspace.db'
$env:RESOLVE_BROWSER_ORIGIN='http://127.0.0.1:5173'
$env:RESOLVE_PROVIDER='offline'
$env:RESOLVE_FALLBACK=''
$env:RESOLVE_TOOL_TRANSPORT='direct'
$env:RESOLVE_KNOWLEDGE_PROVIDER='synthetic'
New-Item -ItemType Directory -Path .local -Force | Out-Null
$env:RESOLVE_JWT_SECRET = (& $py -c "import re, secrets; from pathlib import Path; p = Path('.local/jwt_secret'); k = p.read_text(encoding='ascii').strip() if p.exists() else ''; valid = bool(re.fullmatch(r'[A-Za-z0-9_-]{43,256}', k) and len(set(k)) >= 16); k = k if valid else secrets.token_urlsafe(48); p.write_text(k, encoding='ascii') if not valid else None; print(k)")
if ($LASTEXITCODE -or -not $env:RESOLVE_JWT_SECRET) {throw 'Failed to load or create local JWT secret'}
if ($Service -eq 'outbox') {
    if (-not (Test-Path -LiteralPath .local/workspace.db)) {throw 'Initialize the local workspace first.'}
    & $py -m src.backend.outbox
    exit $LASTEXITCODE
}
if ($Initialize) {
    if (Test-Path -LiteralPath .local/workspace.db) {throw 'Dashboard database already exists. Restart without -Initialize.'}
    New-Item -ItemType Directory -Path .local -Force | Out-Null
    & $py -m alembic upgrade head
    if ($LASTEXITCODE) {throw 'Migration failed'}
    & $py -m src.backend.seed --customers 6 --orders 14
    if ($LASTEXITCODE) {throw 'Seed failed'}
}
if (-not (Test-Path -LiteralPath .local/workspace.db)) {throw 'Use -Initialize on the first launch.'}
if ($Initialize -or $Bootstrap) {
    $env:RESOLVE_ALLOW_BOOTSTRAP='1'
    try { & $py -m src.backend.bootstrap } finally {Remove-Item Env:RESOLVE_ALLOW_BOOTSTRAP}
    if ($LASTEXITCODE) {throw 'Bootstrap incomplete. Retry using -Service api -Bootstrap.'}
}
if ($TicketHistory) {
    & $py -m scripts.dashboard_data
    if ($LASTEXITCODE) {throw 'Synthetic ticket fixture failed'}
}
& $py -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
