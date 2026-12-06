import pytest

from saga.orchestrator import Orchestrator
from sync_common.listing_api_client import ListingApiError
from sync_common.messages import (
    AnalyzeEntry,
    EntryAnalyzed,
    PageFailed,
    PageScraped,
    ScanRequested,
    ScrapePage,
)

SEARCH = {"id": "s1", "criteria": {"keywords": ["toaletka"], "priceMax": 500}}


class FakeApi:
    """Stands in for the Listings API's scan job endpoints, with the same semantics:
    pages are sets, finishing a finished job is refused (409 -> False)."""

    def __init__(self, search=SEARCH):
        self.search = search
        self.job = {"status": "created", "totalPages": None, "step": None, "matchedCount": 0, "error": None}
        self.done: set[int] = set()
        self.failed: set[int] = set()

    def get_search(self, search_id):
        if self.search is None:
            raise ListingApiError("not found", status=404)
        return self.search

    def get_scan_job(self, job_id):
        return self.view()

    def view(self):
        return {**self.job, "pagesDone": len(self.done), "pagesFailed": len(self.failed)}

    def update_scan_job(self, job_id, status=None, error=None, search_id=None, total_pages=None, step=None):
        if self.job["status"] in ("succeeded", "failed"):
            return False
        if status:
            self.job["status"] = status
            self.job["error"] = error
        if total_pages is not None:
            self.job["totalPages"] = total_pages
        if step:
            self.job["step"] = step
        return True

    def record_page(self, job_id, page, outcome, matched=0, error=None):
        target = self.done if outcome == "done" else self.failed
        if page not in self.done | self.failed:
            self.job["matchedCount"] += matched
        target.add(page)
        return self.view()


class FakeSender:
    def __init__(self):
        self.sent = []

    def send(self, queue_url, message):
        self.sent.append((queue_url, message))

    def send_all(self, queue_url, messages):
        for message in messages:
            self.send(queue_url, message)


@pytest.fixture(autouse=True)
def scraper_queue(monkeypatch):
    monkeypatch.setenv("SCRAPER_QUEUE_URL", "scraper-q")


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def saga(api, sender):
    return Orchestrator(api, sender)


def test_scan_requested_marks_running_and_sends_entry_analysis(saga, api, sender):
    saga.handle(ScanRequested("j1", "s1", maxPages=5))
    assert api.job["status"] == "running" and api.job["step"] == "analyzing"
    assert sender.sent == [
        ("scraper-q", AnalyzeEntry("j1", "s1", source="olx", criteria=SEARCH["criteria"], maxPages=5))
    ]


def test_missing_search_fails_the_job(sender):
    api = FakeApi(search=None)
    Orchestrator(api, sender).handle(ScanRequested("j1", "s1"))
    assert api.job["status"] == "failed" and "not found" in api.job["error"]
    assert sender.sent == []


def test_entry_analyzed_fans_out_pages_two_to_n(saga, api, sender):
    saga.handle(ScanRequested("j1", "s1"))
    sender.sent.clear()
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=4, found=40, matched=40))
    assert api.job["totalPages"] == 4 and api.job["step"] == "scraping"
    assert [m.page for _, m in sender.sent] == [2, 3, 4]
    assert all(isinstance(m, ScrapePage) and q == "scraper-q" for q, m in sender.sent)
    assert api.done == {1}


def test_duplicate_entry_analyzed_does_not_send_pages_again(saga, api, sender):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=3, found=1, matched=1))
    sent = len(sender.sent)
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=3, found=1, matched=1))
    assert len(sender.sent) == sent
    assert api.job["matchedCount"] == 1


def test_single_page_search_succeeds_after_analysis(saga, api):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=1, found=5, matched=5))
    assert api.job["status"] == "succeeded" and api.job["step"] == "done"


def test_all_pages_done_succeeds_once_even_with_duplicates(saga, api):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=3, found=1, matched=1))
    saga.handle(PageScraped("j1", "s1", page=2, found=1, matched=1))
    saga.handle(PageScraped("j1", "s1", page=2, found=1, matched=1))
    assert api.job["status"] == "running"
    saga.handle(PageScraped("j1", "s1", page=3, found=1, matched=1))
    assert api.job["status"] == "succeeded"
    assert api.job["matchedCount"] == 3
    # A late duplicate after the finish changes nothing.
    saga.handle(PageScraped("j1", "s1", page=3, found=1, matched=1))
    assert api.job["status"] == "succeeded"


def test_failed_page_fails_the_job_when_the_rest_is_in(saga, api):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=3, found=1, matched=1))
    saga.handle(PageFailed("j1", "s1", page=2, error="HTTP 403 (after 3 attempts)"))
    assert api.job["status"] == "running"
    saga.handle(PageScraped("j1", "s1", page=3, found=1, matched=1))
    assert api.job["status"] == "failed" and api.job["error"] == "1 of 3 pages failed"


def test_blocked_page_fails_the_job_at_once(saga, api):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(EntryAnalyzed("j1", "s1", totalPages=5, found=1, matched=1))
    saga.handle(PageFailed("j1", "s1", page=3, error="HTTP 429", blocked=True))
    assert api.job["status"] == "failed" and "Blocked" in api.job["error"]
    # Pages still in flight after the block do not reopen the job.
    saga.handle(PageScraped("j1", "s1", page=2, found=1, matched=1))
    assert api.job["status"] == "failed"


def test_failed_entry_analysis_fails_the_job(saga, api):
    saga.handle(ScanRequested("j1", "s1"))
    saga.handle(PageFailed("j1", "s1", page=1, error="Listing data missing"))
    assert api.job["status"] == "failed" and api.job["error"].startswith("Entry analysis failed")


def test_scan_requested_for_a_finished_job_sends_nothing(saga, api, sender):
    api.job["status"] = "failed"
    saga.handle(ScanRequested("j1", "s1"))
    assert sender.sent == []
