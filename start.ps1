# Starts the whole MCP Gateway POC: idp, registry (+UI), mock services, gateway, crawler, seed.
# Usage:  powershell -ExecutionPolicy Bypass -File .\start.ps1           (clean start)
#         powershell -ExecutionPolicy Bypass -File .\start.ps1 -Keep     (keep registry data)
param([switch]$Keep)

$ErrorActionPreference = "Stop"
$py = Join-Path $env:USERPROFILE ".venvs\mcpgw-poc\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Python venv not found at $py (see README)" }

Set-Location $PSScriptRoot
$env:PYTHONPATH = $PSScriptRoot
$env:PYTHONUTF8 = "1"

if (-not (Test-Path "ui\dist\index.html")) {
    Write-Host "Building UI..."
    Push-Location ui; npm install; npm run build; Pop-Location
}

$flags = @("--seed")
if (-not $Keep) { $flags = @("--fresh") + $flags }
& $py scripts\run_all.py @flags
