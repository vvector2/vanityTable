<#
.SYNOPSIS
  Runs the whole app locally: LocalStack (DynamoDB, S3, SQS), the listings API, the scan pipeline and the UI.

.DESCRIPTION
  Usage: launch [-UiPort 5174]   (scripts\win\launch.cmd calls this script)
  - Starts docker-compose.local-dependencies.yml through WSL (Docker is not installed on Windows).
  - Installs Python and npm dependencies when they are missing.
  - Runs the API on http://localhost:8000 and the UI on http://localhost:5173 (or -UiPort).
  - Runs the scan pipeline (jobOrchestrator, olxScraper with 4 workers, listingPublisher) against
    LocalStack SQS through syncCommon's local_sqs_worker, so the UI's scan button starts a real scan
    into the local API (docs/feature/SyncScaling.Feature.md).
  - Sign-in and API tokens use the dev Cognito pool, so it needs AWS credentials for the dev account
    (reads the dev Terraform outputs, see cognito-settings.ps1).
  Ctrl+C stops everything, including LocalStack. The table is recreated empty on every launch; fill it with the
  scan button or quickSync.
#>
param(
    # UI port; change it when 5173 is already taken.
    [int]$UiPort = 5173
)

$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$compose = "docker compose -f docker-compose.local-dependencies.yml"

function Invoke-Wsl([string]$command) {
    # WSL starts in the Windows working directory mapped to /mnt/c/...
    Push-Location $root
    try { wsl -e sh -c $command } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "WSL command failed: $command" }
}

# WSL shuts its VM down (and Docker with it) shortly after the last wsl process exits,
# so keep one running for as long as the app runs.
. "$PSScriptRoot\cognito-settings.ps1"
Write-Host "==> Reading the dev Cognito settings from Terraform" -ForegroundColor Cyan
$cognito = Get-CognitoSettings -Env dev
if ($UiPort -ne 5173) { Write-Warning "Cognito redirects sign-in back to http://localhost:5173/ only (dev_callback_urls)." }

$wslKeepAlive = Start-Process wsl -ArgumentList "-e", "sleep", "infinity" -WindowStyle Hidden -PassThru
$api = $null
$workers = @()

try {
    Write-Host "==> Starting local dependencies (LocalStack) in WSL" -ForegroundColor Cyan
    Invoke-Wsl "$compose up -d --wait"

    Write-Host "==> Checking backend dependencies" -ForegroundColor Cyan
    $env:PIPENV_VENV_IN_PROJECT = "1"
    Push-Location "$root\listingApi"
    try {
        if (-not (Test-Path ".venv")) { python -m pipenv install --dev }
    } finally { Pop-Location }

    # The scan pipeline: one pipenv project per Lambda (olxScraper also needs Chromium).
    foreach ($project in "jobOrchestrator", "olxScraper", "listingPublisher") {
        Write-Host "==> Checking $project dependencies" -ForegroundColor Cyan
        Push-Location "$root\$project"
        try {
            if (-not (Test-Path ".venv")) {
                python -m pipenv install --dev
                if ($LASTEXITCODE -ne 0) { throw "pipenv install failed in $project" }
                if ($project -eq "olxScraper") {
                    python -m pipenv run playwright install chromium
                    if ($LASTEXITCODE -ne 0) { throw "playwright install failed" }
                }
            }
        } finally { Pop-Location }
    }

    Write-Host "==> Checking UI dependencies" -ForegroundColor Cyan
    if (-not (Test-Path "$root\ui\node_modules")) { npm --prefix "$root\ui" install }

    # The scan pipeline talks to the local API with the dev sync client; its secret is read here
    # from the dev SSM (needs your AWS credentials) and handed over.
    # 127.0.0.1, not localhost: on Windows localhost tries IPv6 first, which uvicorn does not
    # listen on, and Python's urllib waits about 2 s for that before every request.
    $env:LISTING_API_URL = "http://127.0.0.1:8000"
    $env:COGNITO_TOKEN_URL = $cognito.TokenUrl
    $env:COGNITO_CLIENT_ID = $cognito.SyncClientId
    $env:COGNITO_CLIENT_SECRET = Get-SsmSecret $cognito.SyncClientSecretParameter
    # "searches" is the API's default searches scope prefix.
    $env:COGNITO_SCOPE = "$($cognito.ScopePrefix)/create $($cognito.ScopePrefix)/read searches/read"
    $env:AWS_DEFAULT_REGION = "eu-central-1"
    $env:AWS_REGION = "eu-central-1"
    # SQS on LocalStack (queues from scripts/local/localstack-init/06-create-scan-queues.sh).
    $env:AWS_ENDPOINT_URL_SQS = "http://localhost:4566"
    $env:AWS_ACCESS_KEY_ID = "test"
    $env:AWS_SECRET_ACCESS_KEY = "test"
    $queues = "http://localhost:4566/000000000000"
    $env:ORCHESTRATOR_QUEUE_URL = "$queues/toaletka-scan-orchestrator"
    $env:SCRAPER_QUEUE_URL = "$queues/toaletka-scan-scraper"
    $env:PUBLISHER_QUEUE_URL = "$queues/toaletka-scan-publisher"
    Write-Host "==> Starting the scan pipeline (orchestrator, 4 scrapers, publisher) on LocalStack SQS" -ForegroundColor Cyan
    foreach ($worker in @(
            @{ Project = "jobOrchestrator"; Queue = "toaletka-scan-orchestrator"; Concurrency = 1; Batch = 10 },
            @{ Project = "olxScraper"; Queue = "toaletka-scan-scraper"; Concurrency = 4; Batch = 1 },
            @{ Project = "listingPublisher"; Queue = "toaletka-scan-publisher"; Concurrency = 1; Batch = 10 })) {
        $workers += Start-Process python -ArgumentList "-m", "pipenv", "run", "python", "-m", "sync_common.local_sqs_worker",
            "--queue", $worker.Queue, "--concurrency", $worker.Concurrency, "--batch-size", $worker.Batch, "--name", $worker.Project `
            -WorkingDirectory "$root\$($worker.Project)\src" -NoNewWindow -PassThru
    }

    # Local settings for the API: everything points at LocalStack. Inherited by the child process.
    $env:COGNITO_ISSUER = $cognito.Issuer
    $env:COGNITO_SCOPE_PREFIX = $cognito.ScopePrefix
    $env:TABLE_NAME = "Listings"
    $env:ALLOWED_ORIGINS = "http://localhost:$UiPort"
    $env:AWS_REGION = "eu-central-1"
    $env:AWS_DEFAULT_REGION = "eu-central-1"
    $env:AWS_ENDPOINT_URL = "http://localhost:4566"
    $env:AWS_ACCESS_KEY_ID = "test"
    $env:AWS_SECRET_ACCESS_KEY = "test"
    # Scans go to the orchestrator queue on LocalStack, where the workers above pick them up.
    $env:SCAN_QUEUE_URL = $env:ORCHESTRATOR_QUEUE_URL
    # AI search: reference images in the LocalStack bucket, hard-coded model answers (no
    # Anthropic calls or credits). Set AI_PROVIDER=anthropic and ANTHROPIC_API_KEY before
    # launch to try the real model.
    $env:USAGE_TABLE_NAME = "Usage"
    $env:IMAGES_BUCKET = "toaletka-search-images"
    if (-not $env:AI_PROVIDER) { $env:AI_PROVIDER = "fake" }

    # The UI signs in against the dev pool; .local files are not committed.
    @(
        "VITE_COGNITO_AUTHORITY=$($cognito.Issuer)"
        "VITE_COGNITO_CLIENT_ID=$($cognito.LocalUiClientId)"
        "VITE_COGNITO_DOMAIN=$($cognito.DomainUrl)"
    ) | Set-Content -Encoding ascii "$root\ui\.env.development.local"

    Write-Host "==> Starting API on http://localhost:8000 (docs: /docs, needs a dev Cognito token)" -ForegroundColor Cyan
    $api = Start-Process python -ArgumentList "-m", "pipenv", "run", "uvicorn", "app.main:app", "--reload", "--port", "8000" `
        -WorkingDirectory "$root\listingApi" -NoNewWindow -PassThru

    Write-Host "==> Starting UI on http://localhost:$UiPort" -ForegroundColor Cyan
    npm --prefix "$root\ui" run dev -- --port $UiPort --strictPort
} finally {
    Write-Host "==> Stopping API, scan pipeline and local dependencies" -ForegroundColor Cyan
    # /T also stops the uvicorn reloader's worker process and the scrapers' browsers.
    if ($api) { taskkill /T /F /PID $api.Id 2>&1 | Out-Null }
    foreach ($worker in $workers) { taskkill /T /F /PID $worker.Id 2>&1 | Out-Null }
    try { Invoke-Wsl "$compose down" } catch { Write-Warning $_ }
    Stop-Process -Id $wslKeepAlive.Id -ErrorAction SilentlyContinue
}
