# Start only the 24/7 polling worker. Usage: scripts/start-worker.ps1 [--interval 15] [--once]
. (Join-Path $PSScriptRoot '_common.ps1')
Ensure-Env
Ensure-Venv
Set-Location $Root

& $Python 'cli.py' 'worker' @args
exit $LASTEXITCODE
