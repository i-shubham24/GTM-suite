$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'

function Ensure-Env {
    $envPath = Join-Path $Root '.env'
    if (-not (Test-Path -LiteralPath $envPath -PathType Leaf)) {
        $examplePath = Join-Path $Root '.env.example'
        if (-not (Test-Path -LiteralPath $examplePath -PathType Leaf)) {
            throw "Cannot create .env because '$examplePath' does not exist."
        }

        Copy-Item -LiteralPath $examplePath -Destination $envPath
        Write-Output 'Created .env from .env.example (mock mode)'
    }
}

function Ensure-Venv {
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        Write-Output 'Creating Python venv...'
        $venvPath = Join-Path $Root '.venv'
        & python -m venv $venvPath
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create the Python venv (exit code $LASTEXITCODE)."
        }

        & $Python -m pip install -q -e ($Root + '[dev]')
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install project dependencies (exit code $LASTEXITCODE)."
        }
    }
}
