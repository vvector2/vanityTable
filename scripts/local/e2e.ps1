<#
.SYNOPSIS
  Runs the end-to-end test: the whole app in Docker Compose, a browser test against it.

.DESCRIPTION
  Usage: e2e [pytest arguments]   e.g. e2e --headed, e2e --headed --slowmo 500, e2e -KeepRunning
  (e2e.cmd in the repo root calls this script)
  - Reads the dev Cognito settings from Terraform and the sync client's secret from SSM
    (needs AWS credentials for the dev account, like launch.cmd).
  - Starts tests/e2e/docker-compose.yml through WSL: LocalStack, a fake OLX, the sync job,
    the Listings API and the UI. Live OLX is never called.
  - Runs pytest in tests/e2e (installs its Python dependencies and Chromium on first use).
  - Stops and removes the containers afterwards, so every run starts with empty tables.
  Sign-in uses your dev user: E2E_USERNAME and E2E_PASSWORD in tests/e2e/.env (see .env.example).
  Uses the same ports as launch.cmd (4566, 5173, 8000), so stop launch first.
#>
param(
    # Leave the containers running after the test (for debugging); stop them with the next run.
    [switch]$KeepRunning,
    # Anything else goes to pytest.
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs
)

$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$e2e = Join-Path $root "tests\e2e"
$envFile = Join-Path $e2e ".env.generated"
# Paths relative to the repo root, as WSL starts there (mapped to /mnt/c/...).
$compose = "docker compose --env-file tests/e2e/.env.generated -f tests/e2e/docker-compose.yml"

function Invoke-Wsl([string]$command) {
    Push-Location $root
    try { wsl -e sh -c $command } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "WSL command failed: $command" }
}

if (-not (Test-Path (Join-Path $e2e ".env")) -and -not $env:E2E_USERNAME) {
    throw "Put E2E_USERNAME and E2E_PASSWORD in tests\e2e\.env first (copy tests\e2e\.env.example)."
}

. "$PSScriptRoot\cognito-settings.ps1"
Write-Host "==> Reading the dev Cognito settings from Terraform" -ForegroundColor Cyan
$cognito = Get-CognitoSettings -Env dev
# Compose reads these for variable substitution. The file holds a client secret: it is not
# committed and is deleted after the run.
@(
    "COGNITO_ISSUER=$($cognito.Issuer)"
    "COGNITO_DOMAIN_URL=$($cognito.DomainUrl)"
    "COGNITO_TOKEN_URL=$($cognito.TokenUrl)"
    "LISTINGS_SCOPE_PREFIX=$($cognito.ScopePrefix)"
    "UI_CLIENT_ID=$($cognito.UiClientId)"
    "SYNC_CLIENT_ID=$($cognito.SyncClientId)"
    "SYNC_CLIENT_SECRET=$(Get-SsmSecret $cognito.SyncClientSecretParameter)"
) | Set-Content -Encoding ascii $envFile

# WSL shuts its VM down (and Docker with it) after the last wsl process exits.
$wslKeepAlive = Start-Process wsl -ArgumentList "-e", "sleep", "infinity" -WindowStyle Hidden -PassThru
$exitCode = 1
try {
    Write-Host "==> Building and starting the app in Docker Compose (WSL)" -ForegroundColor Cyan
    Invoke-Wsl "$compose down -v --remove-orphans >/dev/null 2>&1; $compose up -d --build --wait"

    Write-Host "==> Checking test dependencies" -ForegroundColor Cyan
    $env:PIPENV_VENV_IN_PROJECT = "1"
    Push-Location $e2e
    try {
        if (-not (Test-Path ".venv")) {
            python -m pipenv install --dev
            if ($LASTEXITCODE -ne 0) { throw "pipenv install failed" }
        }
        # Every run: it does nothing when the browser for this Playwright version is already
        # there, and a venv made or upgraded elsewhere may lack it.
        python -m pipenv run playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw "playwright install failed" }

        Write-Host "==> Running the end-to-end test" -ForegroundColor Cyan
        python -m pipenv run pytest -v @PytestArgs
        $exitCode = $LASTEXITCODE
    } finally { Pop-Location }

    if ($exitCode -ne 0) {
        Write-Host "==> Test failed. Container logs (last 80 lines each):" -ForegroundColor Yellow
        Invoke-Wsl "$compose logs --no-color --tail 80 sync-job listing-api fake-olx"
        Write-Host "Traces and screenshots: tests\e2e\test-results (open a trace with: pipenv run playwright show-trace <trace.zip>)"
    }
} finally {
    if ($KeepRunning) {
        Write-Host "==> Containers left running (-KeepRunning); the next run replaces them" -ForegroundColor Cyan
    } else {
        Write-Host "==> Stopping the app" -ForegroundColor Cyan
        try { Invoke-Wsl "$compose down -v" } catch { Write-Warning $_ }
        Remove-Item $envFile -ErrorAction SilentlyContinue
    }
    Stop-Process -Id $wslKeepAlive.Id -ErrorAction SilentlyContinue
}
exit $exitCode
