#!/usr/bin/env bash
# End-to-end test job of .github/workflows/ci.yml: the whole app in Docker Compose
# (tests/e2e/docker-compose.yml, fake OLX, dev Cognito), then the pytest + Playwright test.
# Needs no AWS credentials. Reads from the environment: E2E_USERNAME, E2E_PASSWORD (a dev Cognito
# user) and SYNC_CLIENT_SECRET (the dev sync client's secret). Never prompts.
# Usage: ./scripts/ci/e2e.sh [pytest arguments]
# On your machine use scripts\win\e2e.cmd (scripts/local/e2e.ps1) instead.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

for name in E2E_USERNAME E2E_PASSWORD SYNC_CLIENT_SECRET; do
  if [[ -z "${!name:-}" ]]; then
    echo "error: $name is not set (see tests/e2e/README.md)" >&2
    exit 1
  fi
done

compose=(docker compose --env-file tests/e2e/dev-cognito.env -f tests/e2e/docker-compose.yml)

cleanup() { "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "==> Building and starting the app in Docker Compose"
"${compose[@]}" up -d --build --wait

echo "==> Installing test dependencies"
cd tests/e2e
export PIPENV_VENV_IN_PROJECT=1
pipenv sync --dev
pipenv run playwright install --with-deps chromium

echo "==> Running the end-to-end test"
status=0
pipenv run pytest -v "$@" || status=$?

if [[ $status -ne 0 ]]; then
  echo "==> Test failed. Container logs (last 80 lines each):"
  cd "$root"
  "${compose[@]}" logs --no-color --tail 80 job-orchestrator olx-scraper listing-publisher listing-api fake-olx || true
fi
exit "$status"
