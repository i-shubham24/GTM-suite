# Start the API and web dashboard in separate PowerShell windows.
$powerShellCommand = if ($PSVersionTable.PSEdition -eq 'Core') { 'pwsh' } else { 'powershell' }
$powerShellExe = (Get-Command $powerShellCommand -ErrorAction Stop).Source
$apiScript = Join-Path $PSScriptRoot 'start-api.ps1'
$webScript = Join-Path $PSScriptRoot 'start-web.ps1'
$startedProcesses = @()

try {
    $apiProcess = Start-Process -FilePath $powerShellExe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$apiScript`"" -PassThru
    $startedProcesses += $apiProcess
    $webProcess = Start-Process -FilePath $powerShellExe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$webScript`"" -PassThru
    $startedProcesses += $webProcess
} catch {
    foreach ($process in $startedProcesses) {
        Stop-Process -Id $process.Id -ErrorAction SilentlyContinue
    }
    throw
}

Write-Output "Started API (PID $($apiProcess.Id)) and web (PID $($webProcess.Id))."
