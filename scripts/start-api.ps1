# Start only the FastAPI backend. Usage: scripts/start-api.ps1 [--reload] [--port 8000] [--host 127.0.0.1]
. (Join-Path $PSScriptRoot '_common.ps1')
Ensure-Env
Ensure-Venv
Set-Location $Root

& $Python 'cli.py' 'serve' @args
exit $LASTEXITCODE
