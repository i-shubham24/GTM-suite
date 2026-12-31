# Start only the Next.js dashboard.
# Usage: scripts/start-web.ps1            (dev server)
#        scripts/start-web.ps1 prod       (build + production server)
# Proxies /api/* to $API_ORIGIN (default http://127.0.0.1:8000).
. (Join-Path $PSScriptRoot '_common.ps1')

$webRoot = Join-Path $Root 'dashboard\web'
Set-Location $webRoot

if (-not (Test-Path -LiteralPath (Join-Path $webRoot 'node_modules') -PathType Container)) {
    & npm install
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

if ($args.Count -gt 0 -and $args[0] -eq 'prod') {
    & npm run build
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & npm run start
} else {
    & npm run dev
}

exit $LASTEXITCODE
