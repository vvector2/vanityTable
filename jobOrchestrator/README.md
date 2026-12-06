# JobOrchestrator

The scan saga's orchestrator (`docs/feature/SyncScaling.Feature.md`). A Lambda triggered by the orchestrator queue: it reads `ScanRequested` (from the Listings API) and the scrapers' results (`EntryAnalyzed`, `PageScraped`, `PageFailed`), records progress on the scan job through the Listings API, and sends the next steps to the scraper queue.

```
src/
  handler.py            Lambda entry point (handler.lambda_handler)
  saga/
    orchestrator.py     the saga: start, fan out pages, record pages, finish or fail the job
    recipes.py          which source a search is scanned on (only OLX today)
tests/                  pytest, with a fake Listings API and queue
```

State lives in the scan job, never in the Lambda: pages are number sets (a message delivered twice counts once), and finishing a job is conditional on it still running (409 otherwise).

```
pipenv install --dev
pipenv run pytest -q
docker build --platform linux/amd64 --provenance=false -f jobOrchestrator/Dockerfile -t toaletka-job-orchestrator .   # from the repository root
```

Env: `SCRAPER_QUEUE_URL`, plus `LISTING_API_URL` and `COGNITO_*` (`syncCommon/sync_common/settings.py`).
