"""OlxScraper Lambda: loads one OLX results page per message from the scraper queue.

AnalyzeEntry (page 1, page count) and ScrapePage (page N) come from JobOrchestrator. Matches go
to the publisher queue, the page's result back to the orchestrator queue. See scraper.py.
Up to 4 run at once (event source mapping maximum concurrency); each keeps its Chromium open
between messages while the Lambda is warm.

| Env variable                  | Default                                                        |
| ----------------------------- | -------------------------------------------------------------- |
| `ORCHESTRATOR_QUEUE_URL`      | required                                                       |
| `PUBLISHER_QUEUE_URL`         | required                                                       |
| `MAX_PAGES`                   | all pages                                                      |
| `PAGE_ATTEMPTS`               | `3` (loads per page on 403, 5xx, timeout or network error)     |
| `PAGE_RETRY_MAX_WAIT_SECONDS` | `60` (a failed page is loaded again after a random 30 to 60 s) |
| `PAGE_JITTER_SECONDS`         | `5` (random wait before a page load)                           |
| `LISTING_API_URL`, `COGNITO_*` | see sync_common/settings.py                                   |
"""

import os
import threading

from bots.olx_browser_bot import (
    PAGE_ATTEMPTS,
    RETRY_MAX_WAIT_SECONDS,
    FetchStopped,
    OlxBrowser,
    ResultsPage,
    fetch_results_page,
)
from scraper import Scraper, ScraperSettings
from sync_common.queues import SqsSender, handle_sqs_event
from sync_common.settings import api_client, required, setup_logging

setup_logging()

# One browser per thread: one on Lambda, one per worker thread in local runs (local_sqs_worker).
_local = threading.local()
_scraper: Scraper | None = None
_scraper_lock = threading.Lock()


def fetch(query: str, page_number: int) -> ResultsPage:
    browser: OlxBrowser | None = getattr(_local, "browser", None)
    if browser is None:
        browser = _local.browser = OlxBrowser()
    try:
        return fetch_results_page(
            browser,
            query,
            page_number,
            attempts=int(os.environ.get("PAGE_ATTEMPTS", PAGE_ATTEMPTS)),
            retry_max_wait=float(os.environ.get("PAGE_RETRY_MAX_WAIT_SECONDS", RETRY_MAX_WAIT_SECONDS)),
        )
    except FetchStopped:
        raise
    except Exception:
        # The browser may be broken (crashed, out of memory): start a new one for the next page.
        browser.close()
        raise


def settings() -> ScraperSettings:
    max_pages = os.environ.get("MAX_PAGES")
    return ScraperSettings(
        orchestrator_queue_url=required("ORCHESTRATOR_QUEUE_URL"),
        publisher_queue_url=required("PUBLISHER_QUEUE_URL"),
        max_pages=int(max_pages) if max_pages else None,
        jitter_seconds=float(os.environ.get("PAGE_JITTER_SECONDS", 5)),
    )


def scraper() -> Scraper:
    global _scraper
    with _scraper_lock:
        if _scraper is None:
            _scraper = Scraper(settings(), api_client(), SqsSender(), fetch)
        return _scraper


def lambda_handler(event, context):
    return handle_sqs_event(event, scraper().handle)
