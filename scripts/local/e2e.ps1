<#
.SYNOPSIS
  Runs the end-to-end test: the whole app in Docker Compose, a browser test against it.

.DESCRIPTION
  Usage: e2e [pytest arguments]   e.g. e2e --headed, e2e --headed --slowmo 500, e2e -KeepRunning
  (scripts\win\e2e.cmd calls this script)
  - No AWS credentials needed: the public dev Cognito settings are in tests/e2e/dev-cognito.env,
    the secrets in tests/e2e/.env (E2E_USERNAME, E2E_PASSWORD, SYNC_CLIENT_SECRET; see
    .env.example). Environment variables win over the file.
  - Starts tests/e2e/docker-compose.yml through WSL: LocalStack, a fake OLX, the sync job,
    the Listings API and the UI. Live OLX is never called.
  - Runs pytest in tests/e2e (installs its Python dependencies and Chromium on first use).
  - Stops and removes the containers afterwards, so every run starts with empty tables.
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
# Paths relative to the repo root, as WSL starts there (mapped to /mnt/c/...).
$compose = "docker compose --env-file tests/e2e/dev-cognito.env -f tests/e2e/docker-compose.yml"

function Invoke-Wsl([string]$command) {
    Push-Location $root
    try { wsl -e sh -c $command } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "WSL command failed: $command" }
}

# Secrets: environment variables win over tests/e2e/.env.
$fileValues = @{}
$dotEnv = Join-Path $e2e ".env"
if (Test-Path $dotEnv) {
    foreach ($line in Get-Content $dotEnv) {
        $line = $line.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) { continue }
        $key, $value = $line.Split("=", 2)
        $fileValues[$key.Trim()] = $value.Trim().Trim('"').Trim("'")
    }
}
foreach ($name in "E2E_USERNAME", "E2E_PASSWORD", "SYNC_CLIENT_SECRET") {
    if (-not [Environment]::GetEnvironmentVariable($name)) {
        if (-not $fileValues[$name]) {
            throw "Set $name in tests\e2e\.env first (copy tests\e2e\.env.example)."
        }
        [Environment]::SetEnvironmentVariable($name, $fileValues[$name])
    }
}
# Compose runs in WSL and reads SYNC_CLIENT_SECRET for variable substitution; WSLENV passes it on.
$env:WSLENV = (@($env:WSLENV, "SYNC_CLIENT_SECRET") | Where-Object { $_ }) -join ":"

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
        Invoke-Wsl "$compose logs --no-color --tail 80 job-orchestrator olx-scraper listing-publisher listing-api fake-olx"
        Write-Host "Traces and screenshots: tests\e2e\test-results (open a trace with: pipenv run playwright show-trace <trace.zip>)"
    }
} finally {
    if ($KeepRunning) {
        Write-Host "==> Containers left running (-KeepRunning); the next run replaces them" -ForegroundColor Cyan
    } else {
        Write-Host "==> Stopping the app" -ForegroundColor Cyan
        try { Invoke-Wsl "$compose down -v" } catch { Write-Warning $_ }
    }
    Stop-Process -Id $wslKeepAlive.Id -ErrorAction SilentlyContinue
}
exit $exitCode
