"""OlxScraper's work for one message: load one OLX results page and pass on what it found.

- AnalyzeEntry: load page 1, send its matches to the publisher queue, report EntryAnalyzed
  (with the page count) to the orchestrator.
- ScrapePage: load page N, send its matches to the publisher queue, report PageScraped.
- A page that cannot be read is reported as PageFailed (`blocked` for 429 or captcha), so the
  orchestrator decides; nothing is raised for it, because SQS redelivery would load the page again.
- Pages of a job that is no longer running (finished, failed, blocked) are dropped unread.
"""

import logging
import random
import time
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, Protocol

from bots.olx_browser_bot import FetchStopped, ResultsPage
from matching import matching_listings
from sync_common.messages import (
    AnalyzeEntry,
    EntryAnalyzed,
    Message,
    PageFailed,
    PageScraped,
    PublishListing,
    ScrapePage,
)
from sync_common.queues import Sender

logger = logging.getLogger(__name__)

SOURCE = "olx"
ACTIVE_STATUSES = ("created", "running")

# (query, page number) -> the results page; raises FetchStopped.
PageFetcher = Callable[[str, int], ResultsPage]


class ScanJobReader(Protocol):
    def get_scan_job(self, job_id: str) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ScraperSettings:
    orchestrator_queue_url: str
    publisher_queue_url: str
    # Upper limit of pages per scan; None: every page OLX reports.
    max_pages: int | None = None
    # Random wait of 0 to this many seconds before a page load, so parallel loads are not in step.
    jitter_seconds: float = 5.0


def olx_query(criteria: dict[str, Any]) -> str:
    """OLX takes one search term, so only the first keyword is used for now."""
    keywords = criteria.get("keywords") or []
    if not keywords:
        raise ValueError("The search has no keywords")
    return str(keywords[0])


class Scraper:
    def __init__(
        self,
        settings: ScraperSettings,
        jobs: ScanJobReader,
        sender: Sender,
        fetch: PageFetcher,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings
        self._jobs = jobs
        self._sender = sender
        self._fetch = fetch
        self._sleep = sleep

    def handle(self, message: Message) -> None:
        match message:
            case AnalyzeEntry():
                self.scrape(message, 1, message.criteria, message.maxPages)
            case ScrapePage():
                self.scrape(message, message.page, message.criteria, None)
            case _:
                logger.warning("Ignoring %s for job %s: not a scraper message", message.type, message.jobId)

    def scrape(self, message: Message, page_number: int, criteria: dict[str, Any], max_pages: int | None) -> None:
        job_id, search_id = message.jobId, message.searchId
        status = self._jobs.get_scan_job(job_id).get("status")
        if status not in ACTIVE_STATUSES:
            logger.info("Job %s is %s, dropping page %d", job_id, status, page_number)
            return
        if self._settings.jitter_seconds > 0:
            self._sleep(random.uniform(0, self._settings.jitter_seconds))
        try:
            page = self._fetch(olx_query(criteria), page_number)
        except FetchStopped as error:
            self._report(PageFailed(job_id, search_id, page=page_number, error=str(error), blocked=error.blocked))
            return
        except Exception as error:  # noqa: BLE001 - reported, so the saga does not wait for this page
            logger.exception("Page %d of job %s failed", page_number, job_id)
            self._report(PageFailed(job_id, search_id, page=page_number, error=f"{type(error).__name__}: {error}"))
            return

        matches = matching_listings(page.listings, criteria)
        # Published before the page is reported, so a job that succeeded has all its listings queued.
        self._sender.send_all(
            self._settings.publisher_queue_url,
            (PublishListing(job_id, search_id, source=SOURCE, listing=listing) for listing in matches),
        )
        if isinstance(message, AnalyzeEntry):
            limits = [page.total_pages, max_pages, self._settings.max_pages]
            total = min(limit for limit in limits if limit)
            self._report(EntryAnalyzed(job_id, search_id, totalPages=total, found=len(page.listings), matched=len(matches)))
        else:
            self._report(PageScraped(job_id, search_id, page=page_number, found=len(page.listings), matched=len(matches)))

    def _report(self, message: Message) -> None:
        self._sender.send(self._settings.orchestrator_queue_url, message)

