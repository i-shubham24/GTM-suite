param(
  [string]$HostAddress = $(if ($env:VIDEO_SERVICE_HOST) { $env:VIDEO_SERVICE_HOST } else { "127.0.0.1" }),
  [int]$Port = $(if ($env:VIDEO_SERVICE_PORT) { [int]$env:VIDEO_SERVICE_PORT } else { 3123 }),
  [string]$MediaRoot = $env:MEDIA_ROOT,
  [string]$RenderOutDir = $env:RENDER_OUT_DIR,
  [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$ServiceRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ServiceRoot

if (-not $MediaRoot) {
  $MediaRoot = Join-Path $RepoRoot "data\media"
}
if (-not $RenderOutDir) {
  $RenderOutDir = Join-Path $RepoRoot "data\renders\video"
}

New-Item -ItemType Directory -Force -Path $MediaRoot | Out-Null
New-Item -ItemType Directory -Force -Path $RenderOutDir | Out-Null

$env:VIDEO_SERVICE_HOST = $HostAddress
$env:VIDEO_SERVICE_PORT = "$Port"
$env:MEDIA_ROOT = $MediaRoot
$env:RENDER_OUT_DIR = $RenderOutDir

Push-Location $ServiceRoot
try {
  if (-not (Test-Path "node_modules")) {
    Write-Host "Installing video_service dependencies..."
    npm ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }

  Write-Host "Running TypeScript check..."
  npm run typecheck
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  if ($CheckOnly) {
    Write-Host "Starting video_service briefly to verify /health on http://$HostAddress`:$Port ..."
    $proc = Start-Process -FilePath "npx.cmd" -ArgumentList "tsx", "src/server.ts" -WorkingDirectory $ServiceRoot -PassThru -NoNewWindow
    try {
      $healthy = $false
      for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 500
        try {
          $resp = Invoke-RestMethod -Uri "http://$HostAddress`:$Port/health" -TimeoutSec 2
          if ($resp.ok -eq $true) {
            $healthy = $true
            Write-Host ("Health OK: " + ($resp | ConvertTo-Json -Compress))
            break
          }
        } catch {
          # wait for server listen
        }
      }
      if (-not $healthy) {
        throw "video_service did not pass /health check within 10 seconds."
      }
    } finally {
      if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
      }
    }
    exit 0
  }

  Write-Host "Starting GTM video_service on http://$HostAddress`:$Port"
  npm run server
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
