<#
.SYNOPSIS
  Starts a scan of one search in the running local app, without the UI.

.DESCRIPTION
  Usage: quickSync -SearchId <id> [-Pages 1] [-JobId <id>]
  (scripts\win\quickSync.cmd calls this script)
  - Needs the app running (launch.cmd in another window): it puts a ScanRequested message on the
    local orchestrator queue (LocalStack SQS), and the scan pipeline that launch runs does the rest.
  - -Pages limits the OLX results pages scanned (default 1); 0 scans every page.
  - -JobId reports on an existing scan job; by default a new job is created.
  - Sends through syncCommon\sync_common\local_send_scan.py, in the jobOrchestrator environment.
  - The UI's scan button does the same for every page; watch the job there.
#>
param(
    # Search to scan; the OLX query comes from its keywords.
    [Parameter(Mandatory)][string]$SearchId,
    # How many OLX results pages to scan; 0 means every page.
    [int]$Pages = 1,
    # Scan job to report on; default: a new one.
    [string]$JobId
)

$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent

Write-Host "==> Checking the Listings API" -ForegroundColor Cyan
try {
    Invoke-RestMethod "http://127.0.0.1:8000/health" -TimeoutSec 5 | Out-Null
} catch {
    throw "Listings API is not reachable. Start the app with launch.cmd first."
}

$env:PIPENV_VENV_IN_PROJECT = "1"
Push-Location "$root\jobOrchestrator"
try {
    if (-not (Test-Path ".venv")) {
        python -m pipenv install --dev
        if ($LASTEXITCODE -ne 0) { throw "pipenv install failed" }
    }
    $env:AWS_ENDPOINT_URL_SQS = "http://localhost:4566"
    $env:AWS_DEFAULT_REGION = "eu-central-1"
    $env:AWS_ACCESS_KEY_ID = "test"
    $env:AWS_SECRET_ACCESS_KEY = "test"

    Write-Host "==> Requesting a scan of search $SearchId" -ForegroundColor Cyan
    $scanArgs = @("--search-id", $SearchId)
    if ($Pages -gt 0) { $scanArgs += @("--max-pages", $Pages) }
    if ($JobId) { $scanArgs += @("--job-id", $JobId) }
    python -m pipenv run python -m sync_common.local_send_scan @scanArgs
    if ($LASTEXITCODE -ne 0) { throw "Could not request the scan" }
} finally { Pop-Location }
