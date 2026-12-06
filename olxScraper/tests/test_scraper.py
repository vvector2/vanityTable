import pytest

from bots.olx_browser_bot import FetchStopped, ResultsPage
from scraper import Scraper, ScraperSettings, olx_query
from sync_common.messages import (
    AnalyzeEntry,
    EntryAnalyzed,
    PageFailed,
    PageScraped,
    PublishListing,
    ScrapePage,
)

CRITERIA = {"keywords": ["toaletka", "lustro"]}
SETTINGS = ScraperSettings(orchestrator_queue_url="orch-q", publisher_queue_url="pub-q", jitter_seconds=0)


def page(number, total=5, ids=("1", "2")):
    listings = [{"olx_id": i, "title": f"Toaletka {i}"} for i in ids]
    return ResultsPage(number, total, 100, 100, len(listings), 0, listings)


class FakeJobs:
    def __init__(self, status="running"):
        self.status = status

    def get_scan_job(self, job_id):
        return {"status": self.status}


class FakeSender:
    def __init__(self):
        self.sent = []

    def send(self, queue_url, message):
        self.sent.append((queue_url, message))

    def send_all(self, queue_url, messages):
        for message in messages:
            self.send(queue_url, message)

    def to(self, queue_url):
        return [m for q, m in self.sent if q == queue_url]


@pytest.fixture
def sender():
    return FakeSender()


def make(sender, fetch, status="running", settings=SETTINGS):
    return Scraper(settings, FakeJobs(status), sender, fetch, sleep=lambda s: None)


def test_entry_analysis_publishes_page_one_and_reports_the_page_count(sender):
    calls = []

    def fetch(query, number):
        calls.append((query, number))
        return page(number, total=7)

    make(sender, fetch).handle(AnalyzeEntry("j", "s", source="olx", criteria=CRITERIA))
    assert calls == [("toaletka", 1)]
    published = sender.to("pub-q")
    assert [m.listing["olx_id"] for m in published] == ["1", "2"]
    assert all(isinstance(m, PublishListing) and m.searchId == "s" for m in published)
    assert sender.to("orch-q") == [EntryAnalyzed("j", "s", totalPages=7, found=2, matched=2)]
    # Listings are queued before the orchestrator hears about the page.
    assert sender.sent[-1][0] == "orch-q"


@pytest.mark.parametrize("max_pages,env_max,expected", [(3, None, 3), (None, 2, 2), (10, 4, 4), (None, None, 7)])
def test_page_count_is_limited_by_max_pages(sender, max_pages, env_max, expected):
    settings = ScraperSettings("orch-q", "pub-q", max_pages=env_max, jitter_seconds=0)
    make(sender, lambda q, n: page(n, total=7), settings=settings).handle(
        AnalyzeEntry("j", "s", source="olx", criteria=CRITERIA, maxPages=max_pages)
    )
    assert sender.to("orch-q")[0].totalPages == expected


def test_scrape_page_reports_page_scraped(sender):
    make(sender, lambda q, n: page(n, ids=("9",))).handle(ScrapePage("j", "s", source="olx", criteria=CRITERIA, page=4))
    assert len(sender.to("pub-q")) == 1
    assert sender.to("orch-q") == [PageScraped("j", "s", page=4, found=1, matched=1)]


def test_blocked_page_is_reported_as_blocked(sender):
    def fetch(query, number):
        raise FetchStopped("HTTP 429 Too Many Requests", blocked=True)

    make(sender, fetch).handle(ScrapePage("j", "s", source="olx", criteria=CRITERIA, page=2))
    assert sender.to("orch-q") == [PageFailed("j", "s", page=2, error="HTTP 429 Too Many Requests", blocked=True)]
    assert sender.to("pub-q") == []


def test_unexpected_error_is_reported_not_raised(sender):
    def fetch(query, number):
        raise RuntimeError("browser crashed")

    make(sender, fetch).handle(ScrapePage("j", "s", source="olx", criteria=CRITERIA, page=2))
    [failed] = sender.to("orch-q")
    assert failed.page == 2 and not failed.blocked and "browser crashed" in failed.error


@pytest.mark.parametrize("status", ["failed", "succeeded"])
def test_pages_of_a_finished_job_are_dropped_unread(sender, status):
    def fetch(query, number):
        raise AssertionError("must not load")

    make(sender, fetch, status=status).handle(ScrapePage("j", "s", source="olx", criteria=CRITERIA, page=2))
    assert sender.sent == []


def test_search_without_keywords_fails_the_page(sender):
    make(sender, lambda q, n: page(n)).handle(AnalyzeEntry("j", "s", source="olx", criteria={}))
    [failed] = sender.to("orch-q")
    assert isinstance(failed, PageFailed) and failed.page == 1


def test_olx_query_uses_the_first_keyword():
    assert olx_query(CRITERIA) == "toaletka"
