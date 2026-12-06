# OlxScraper

The OLX source adapter and the OlxScraper Lambda of the scan pipeline (`docs/feature/SyncScaling.Feature.md`). One message from the scraper queue is one OLX results page:

- `AnalyzeEntry`: load page 1, send its matches to the publisher queue, report `EntryAnalyzed` (with the page count) to the orchestrator queue.
- `ScrapePage`: load page N, send its matches to the publisher queue, report `PageScraped`.
- A page that cannot be read is reported as `PageFailed` (`blocked` on 429 or captcha); pages of a job that is no longer running are dropped unread.

Up to 4 run at once (event source mapping maximum concurrency). Each keeps its Chromium open between messages while the Lambda is warm.

```
src/
  handler.py                 Lambda entry point (handler.lambda_handler): env settings, browser per thread
  scraper.py                 one message: job check, page load, publish matches, report to the orchestrator
  matching/                  which listings go on to the publisher (every listing for now)
  bots/
    olx_browser_bot.py       OLX results pages (the only code that knows OLX)
tests/                       pytest, with a fake page fetcher and queues
```

Shared code (messages, SQS, Listings API client, local SQS worker) is in `../syncCommon`, installed as an editable path dependency and copied into the image.

## Run locally

```
pipenv install --dev
pipenv run playwright install chromium
pipenv run pytest -q
cd src
pipenv run python bots/olx_browser_bot.py --max-pages 2 --headed   # the bot alone, every page in turn
```

With the app running (`scripts\win\launch.cmd`), the UI's scan button runs the whole pipeline on LocalStack SQS; `scripts\win\quickSync -SearchId <id>` does the same without the UI.

## Container image

Playwright and Chromium are too big for a zip package, so the Lambda runs as a container image. It is built from the repository root, because it also copies `syncCommon/`:

```
docker build --platform linux/amd64 --provenance=false -f olxScraper/Dockerfile -t toaletka-olx-scraper .
```

`./scripts/local/build-scan-images.ps1 [-Push]` builds all three scan images with one tag; `./scripts/local/deploy.sh --env dev` is the full deploy (`infra/README.md`).

## Settings

| Env variable                  | Default                                                        |
| ----------------------------- | -------------------------------------------------------------- |
| `ORCHESTRATOR_QUEUE_URL`      | required                                                       |
| `PUBLISHER_QUEUE_URL`         | required                                                       |
| `MAX_PAGES`                   | all pages                                                      |
| `PAGE_ATTEMPTS`               | `3` (loads per page on 403, 5xx, timeout or network error)     |
| `PAGE_RETRY_MAX_WAIT_SECONDS` | `60` (a failed page is loaded again after a random 30 to 60 s) |
| `PAGE_JITTER_SECONDS`         | `5` (random wait before a page load)                           |
| `OLX_BASE_URL`                | live OLX; the e2e test points it at a fake                     |
| `LISTING_API_URL`, `COGNITO_*` | see `syncCommon/sync_common/settings.py`                      |

A 429 or a captcha stops the whole scan. Every failed response is logged as one `Failed response: {...}` JSON line (status, final URL, redirects, headers with cookie names only, page title, start of the body). In CloudWatch Logs Insights: `filter @message like /Failed response/`.
