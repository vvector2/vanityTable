"""The scan saga: reacts to each step's result and decides the next step.

State lives in the scan job (ScanJobs table, through the Listings API), never in this Lambda,
so any number of orchestrator invocations can run at once:
- pages are recorded in number sets (`POST /scan-job/{id}/pages`), so a message delivered
  twice is counted once
- finishing a job is conditional on it still running (the API answers 409 otherwise)

Steps (docs/feature/SyncScaling.Feature.md):
1. ScanRequested: load the search, mark the job running (step analyzing), send AnalyzeEntry
2. EntryAnalyzed: store totalPages (step scraping), record page 1, send ScrapePage 2..N
3. PageScraped / PageFailed: record the page; when every page is in, finish the job
A blocked source (429, captcha) fails the job at once; scrapers drop pages of a finished job.
"""

import logging
from typing import Any, Protocol

from saga.recipes import recipe_for
from sync_common.listing_api_client import ListingApiError
from sync_common.messages import (
    AnalyzeEntry,
    EntryAnalyzed,
    Message,
    PageFailed,
    PageScraped,
    ScanRequested,
    ScrapePage,
)
from sync_common.queues import Sender

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = ("created", "running")


class ScanJobsApi(Protocol):
    def get_search(self, search_id: str) -> dict[str, Any]: ...

    def get_scan_job(self, job_id: str) -> dict[str, Any]: ...

    def update_scan_job(
        self,
        job_id: str,
        status: str | None = None,
        error: str | None = None,
        search_id: str | None = None,
        total_pages: int | None = None,
        step: str | None = None,
    ) -> bool: ...

    def record_page(
        self, job_id: str, page: int, outcome: str, matched: int = 0, error: str | None = None
    ) -> dict[str, Any]: ...


def is_complete(job: dict[str, Any]) -> bool:
    total = job.get("totalPages")
    return bool(total) and (job.get("pagesDone") or 0) + (job.get("pagesFailed") or 0) >= total


class Orchestrator:
    def __init__(self, api: ScanJobsApi, sender: Sender) -> None:
        self._api = api
        self._sender = sender

    def handle(self, message: Message) -> None:
        match message:
            case ScanRequested():
                self.start(message)
            case EntryAnalyzed():
                self.entry_analyzed(message)
            case PageScraped():
                self.page_scraped(message)
            case PageFailed():
                self.page_failed(message)
            case _:
                logger.warning("Ignoring %s for job %s: not an orchestrator message", message.type, message.jobId)

    def start(self, message: ScanRequested) -> None:
        job_id, search_id = message.jobId, message.searchId
        try:
            search = self._api.get_search(search_id)
        except ListingApiError as error:
            if error.status != 404:
                raise
            self.fail(job_id, search_id, f"Search {search_id} not found")
            return
        recipe = recipe_for(search)
        if not self._api.update_scan_job(job_id, "running", search_id=search_id, step="analyzing"):
            logger.info("Job %s is already finished, not starting it", job_id)
            return
        logger.info("Job %s: analyzing search %s on %s", job_id, search_id, recipe.source)
        self._sender.send(
            recipe.scraper_queue_url,
            AnalyzeEntry(
                job_id, search_id, source=recipe.source, criteria=search.get("criteria") or {}, maxPages=message.maxPages
            ),
        )

    def entry_analyzed(self, message: EntryAnalyzed) -> None:
        job_id, search_id = message.jobId, message.searchId
        job = self._api.get_scan_job(job_id)
        if job.get("status") not in ACTIVE_STATUSES:
            logger.info("Job %s is %s, ignoring EntryAnalyzed", job_id, job.get("status"))
            return
        # A second delivery of EntryAnalyzed must not send every page again.
        first_delivery = not job.get("totalPages")
        total = max(1, message.totalPages)
        if first_delivery and not self._api.update_scan_job(job_id, total_pages=total, step="scraping"):
            return
        job = self._api.record_page(job_id, 1, "done", message.matched)
        logger.info("Job %s: %d pages, page 1 had %d listings, %d matching", job_id, total, message.found, message.matched)
        if first_delivery and total > 1:
            search = self._api.get_search(search_id)
            recipe = recipe_for(search)
            criteria = search.get("criteria") or {}
            self._sender.send_all(
                recipe.scraper_queue_url,
                (ScrapePage(job_id, search_id, source=recipe.source, criteria=criteria, page=p) for p in range(2, total + 1)),
            )
        self.finish_if_complete(job_id, search_id, job)

    def page_scraped(self, message: PageScraped) -> None:
        job = self._api.record_page(message.jobId, message.page, "done", message.matched)
        self.finish_if_complete(message.jobId, message.searchId, job)

    def page_failed(self, message: PageFailed) -> None:
        job_id, search_id = message.jobId, message.searchId
        logger.warning("Job %s: page %d failed%s: %s", job_id, message.page, " (blocked)" if message.blocked else "", message.error)
        if message.blocked:
            # Compensation: stop the whole scan. Listings already published stay; decisions are never touched.
            self.fail(job_id, search_id, f"Blocked by the source on page {message.page}: {message.error}")
            return
        job = self._api.get_scan_job(job_id)
        if not job.get("totalPages"):
            # The entry analysis failed: there are no other pages to wait for.
            self.fail(job_id, search_id, f"Entry analysis failed: {message.error}")
            return
        job = self._api.record_page(job_id, message.page, "failed", error=message.error)
        self.finish_if_complete(job_id, search_id, job)

    def finish_if_complete(self, job_id: str, search_id: str, job: dict[str, Any]) -> None:
        if job.get("status") not in ACTIVE_STATUSES or not is_complete(job):
            return
        failed = job.get("pagesFailed") or 0
        if failed:
            self.fail(job_id, search_id, f"{failed} of {job['totalPages']} pages failed")
            return
        if self._api.update_scan_job(job_id, "succeeded", search_id=search_id, step="done"):
            logger.info("Job %s succeeded: %d pages, %d matching listings", job_id, job["totalPages"], job.get("matchedCount") or 0)

    def fail(self, job_id: str, search_id: str, error: str) -> None:
        if self._api.update_scan_job(job_id, "failed", error, search_id, step="done"):
            logger.warning("Job %s failed: %s", job_id, error)
