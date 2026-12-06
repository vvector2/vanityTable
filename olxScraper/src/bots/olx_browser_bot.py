"""Browser bot that loads OLX search results pages and returns their listings.

Used by the OlxScraper Lambda (handler.py), one results page per call: `analyze_entry` loads
page 1 and reads how many pages there are, `scrape_page` loads one of the other pages.
Run locally (the whole search, page by page): pipenv run python src/bots/olx_browser_bot.py --query toaletki

It drives headless Chromium to https://www.olx.pl/oferty/q-<query>/?page=N and reads the
listing data the OLX app embeds in `window.__PRERENDERED_STATE__`. Each ad is normalized to the
adapter contract in docs/domain.md (section Source listing) plus a few non-personal extras.

Fetching rules (.claude/rules/olx-adapter.md, docs/feature/SyncScaling.Feature.md):
- an honest User-Agent
- stop on HTTP 429 or captcha (FetchStopped with blocked=True); never circumvent blocks
- on HTTP 403, 5xx, a timeout or a network error, wait a random 30 to 60 s and reload
  the same page, up to a few attempts; then stop
- seller data (user, contact, map coordinates) is never stored

Every failed page load is logged with its status, headers, page title and the start of
the body, so blocks (e.g. a 403 from a bot filter) can be told apart in CloudWatch.
"""

import argparse
import html
import json
import logging
import os
import random
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, Response, Route, sync_playwright

logger = logging.getLogger("olx_browser_bot")

# OLX_BASE_URL points the bot at a fake OLX serving fixture pages (tests/e2e); never set on AWS.
BASE_URL = os.environ.get("OLX_BASE_URL") or "https://www.olx.pl/oferty/q-{query}/"
USER_AGENT = "ToaletkaBot/0.1 (private, non-commercial listing watcher; Playwright Chromium)"
# The bot reads data, not pixels: skipping these keeps the load on OLX and its CDN low.
BLOCKED_RESOURCES = {"image", "media", "font"}
CAPTCHA_MARKERS = ("captcha", "cf-challenge", "are you a robot", "jestes robotem", "jesteś robotem")
STATE_VAR = "window.__PRERENDERED_STATE__"
# Pause between results pages of the sequential CLI run (main). At 0.5-1 s OLX's edge returned
# 403 after ~6 pages. The Lambda loads one page per call and waits only a random jitter.
PAGE_DELAY_SECONDS = 15.0
# Added to the page delay: a random 0 to 5 s, so page loads are not evenly spaced.
PAGE_DELAY_JITTER_SECONDS = 5.0
# Lambda has no user namespaces, a tiny /dev/shm and no GPU, so Chromium needs these flags there.
LAMBDA_CHROMIUM_ARGS = ["--no-sandbox", "--no-zygote", "--single-process", "--disable-gpu", "--disable-dev-shm-usage"]
# A failed page is loaded again after a random wait in this range, up to PAGE_ATTEMPTS times in all.
# The wait is long so a rate-based block has time to cool down.
PAGE_ATTEMPTS = 3
RETRY_MIN_WAIT_SECONDS = 30.0
RETRY_MAX_WAIT_SECONDS = 60.0
# Worth another attempt: a bot filter or a short outage, not a request to slow down.
RETRYABLE_STATUSES = {403} | set(range(500, 600))
# How much of a failed response goes to the log.
ERROR_BODY_CHARS = 1500


class FetchStopped(Exception):
    """Raised when a page could not be read: HTTP error, 429, captcha or missing data.

    `retryable` is True when loading the same page again may work (403, 5xx, timeout, network).
    `blocked` is True when OLX asked us to stop (429, captcha): the whole scan must stop.
    """

    def __init__(self, message: str, retryable: bool = False, blocked: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.blocked = blocked


def search_url(query: str, page_number: int) -> str:
    url = BASE_URL.format(query=quote(query))
    return url if page_number == 1 else f"{url}?page={page_number}"


def clean_description(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = re.sub(r"<br\s*/?>", "", raw)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def parse_price(price: dict[str, Any] | None) -> tuple[float | None, str | None]:
    if not price:
        return None, None
    if price.get("free"):
        return 0, "PLN"
    regular = price.get("regularPrice") or {}
    return regular.get("value"), regular.get("currencyCode")


def normalize_ad(ad: dict[str, Any]) -> dict[str, Any]:
    raw_price = ad.get("price") or {}
    price, currency = parse_price(raw_price)
    location = ad.get("location") or {}
    return {
        "olx_id": str(ad["id"]),
        "title": ad.get("title"),
        "description": clean_description(ad.get("description")),
        "price": price,
        "currency": currency,
        "price_label": raw_price.get("displayValue"),
        "negotiable": (raw_price.get("regularPrice") or {}).get("negotiable"),
        "url": ad.get("url"),
        "photo_urls": ad.get("photos") or [],
        "is_active": bool(ad.get("isActive")),
        "status": ad.get("status"),
        "is_promoted": bool(ad.get("isPromoted")),
        "is_business": bool(ad.get("isBusiness")),
        "category_id": (ad.get("category") or {}).get("id"),
        "params": {p["key"]: p.get("value") for p in ad.get("params") or [] if "key" in p},
        "city": location.get("cityName"),
        "region": location.get("regionName"),
        "created_time": ad.get("createdTime"),
        "last_refresh_time": ad.get("lastRefreshTime"),
        "valid_to_time": ad.get("validToTime"),
    }


def read_state(page: Page, document_html: str) -> dict[str, Any]:
    """Returns the app state embedded in the server HTML.

    The app deletes the variable and its script tag after hydration, so the
    state is taken from the navigation response body, not the live DOM.
    """
    marker = document_html.find(STATE_VAR)
    if marker == -1:
        raise FetchStopped(f"{STATE_VAR} not found on {page.url}")
    raw, _ = json.JSONDecoder().raw_decode(document_html, document_html.index('"', marker))
    return json.loads(raw)


def check_for_captcha(page: Page) -> None:
    text = (page.title() + " " + page.inner_text("body")[:5000]).lower()
    if any(marker in text for marker in CAPTCHA_MARKERS):
        logger.warning("Challenge page: title=%r body_start=%r", safe(page.title), re.sub(r"\s+", " ", text[:500]))
        raise FetchStopped(f"Captcha or bot challenge on {page.url}", blocked=True)


def safe(read: Callable[[], Any]) -> Any:
    """Runs a read for the diagnostic log; a failing read must not hide the original error."""
    try:
        return read()
    except Exception as exc:  # noqa: BLE001 - diagnostics only
        return f"<unreadable: {type(exc).__name__}>"


def log_failed_response(page: Page, url: str, response: Response, elapsed: float) -> None:
    """Logs what OLX (or a filter in front of it) sent back.

    The details go in the `response` field of the Lambda's JSON log line, so CloudWatch Insights
    can filter on them (e.g. `response.status`). Plain-text logs (local runs) show only the message.
    """
    headers = safe(response.all_headers)
    if isinstance(headers, dict) and "set-cookie" in headers:
        # Cookie values are not needed to tell a block apart; their names are.
        headers["set-cookie"] = [line.split("=", 1)[0] for line in headers["set-cookie"].split("\n")]
    body = safe(response.text)
    redirects = []
    request = response.request.redirected_from
    while request is not None:
        redirects.append(request.url)
        request = request.redirected_from
    details = {
        "url": url,
        "final_url": response.url,
        "redirected_from": redirects,
        "status": response.status,
        "status_text": response.status_text,
        "elapsed_seconds": round(elapsed, 2),
        "title": safe(page.title),
        "headers": headers,
        "body_length": len(body),
        "body_start": re.sub(r"\s+", " ", body[:ERROR_BODY_CHARS]),
    }
    logger.warning(
        "Failed response: HTTP %d, title %r on %s", response.status, details["title"], url, extra={"response": details}
    )


def load_results_page(page: Page, url: str) -> dict[str, Any]:
    logger.info("Loading %s", url)
    started = time.monotonic()
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    except PlaywrightError as exc:
        # Timeouts and network errors (net::ERR_...) land here.
        elapsed = time.monotonic() - started
        logger.warning("Request failed after %.1f s on %s: %s: %s", elapsed, url, type(exc).__name__, exc)
        raise FetchStopped(f"{type(exc).__name__} on {url}: {str(exc).splitlines()[0]}", retryable=True) from exc
    elapsed = time.monotonic() - started
    if response is None:
        raise FetchStopped(f"No response for {url}", retryable=True)
    if response.status >= 400:
        log_failed_response(page, url, response, elapsed)
    if response.status == 429:
        raise FetchStopped(f"HTTP 429 Too Many Requests on {url}", blocked=True)
    if response.status >= 400:
        raise FetchStopped(f"HTTP {response.status} on {url}", retryable=response.status in RETRYABLE_STATUSES)
    logger.info("HTTP %d in %.1f s", response.status, elapsed)
    check_for_captcha(page)
    listing = (read_state(page, response.text()).get("listing") or {}).get("listing")
    if not listing or "ads" not in listing:
        raise FetchStopped(f"Listing data missing in app state on {url}")
    return listing


def load_with_retries(page: Page, url: str, attempts: int, max_wait: float) -> tuple[dict[str, Any], int]:
    """Loads a results page, loading it again after a random wait on a retryable error.

    Returns the listing data and the number of retries it took. Raises FetchStopped when
    the error is not retryable or the last attempt failed.
    """
    attempts = max(1, attempts)
    for attempt in range(1, attempts + 1):
        try:
            return load_results_page(page, url), attempt - 1
        except FetchStopped as exc:
            if not exc.retryable or attempt == attempts:
                if exc.retryable:
                    raise FetchStopped(f"{exc} (after {attempts} attempts)") from exc
                raise
            wait = random.uniform(min(RETRY_MIN_WAIT_SECONDS, max_wait), max_wait)
            logger.warning("Attempt %d of %d failed: %s; loading again in %.1f s", attempt, attempts, exc, wait)
            time.sleep(wait)
    raise AssertionError("unreachable")


def chromium_args() -> list[str]:
    return LAMBDA_CHROMIUM_ARGS if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") else []


def block_heavy_resources(route: Route) -> None:
    if route.request.resource_type in BLOCKED_RESOURCES:
        route.abort()
    else:
        route.continue_()


class OlxBrowser:
    """One Chromium page, opened on first use and kept open, so a warm Lambda reuses it.

    Not thread-safe (Playwright's sync API is bound to its thread): use one per thread.
    """

    def __init__(self, headed: bool = False) -> None:
        self._headed = headed
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def page(self) -> Page:
        if self._page is None or self._page.is_closed() or not (self._browser and self._browser.is_connected()):
            self.close()
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=not self._headed, args=chromium_args())
            self._context = self._browser.new_context(user_agent=USER_AGENT, locale="pl-PL")
            self._context.route("**/*", block_heavy_resources)
            self._page = self._context.new_page()
        return self._page

    def close(self) -> None:
        """Closes everything; the next page() starts a new browser."""
        closers = []
        if self._browser is not None:
            closers.append(self._browser.close)
        if self._playwright is not None:
            closers.append(self._playwright.stop)
        for close in closers:
            try:
                close()
            except Exception:  # noqa: BLE001 - a crashed browser cannot be closed cleanly
                logger.debug("Closing the browser failed", exc_info=True)
        self._playwright = self._browser = self._context = self._page = None

    def __enter__(self) -> "OlxBrowser":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass
class ResultsPage:
    """One results page: its listings (normalized, unique within the page) and OLX's counts."""

    page_number: int
    total_pages: int
    total_elements: int | None
    visible_elements: int | None
    ad_count: int
    retries: int
    listings: list[dict[str, Any]] = field(default_factory=list)


def fetch_results_page(
    browser: OlxBrowser,
    query: str,
    page_number: int,
    attempts: int = PAGE_ATTEMPTS,
    retry_max_wait: float = RETRY_MAX_WAIT_SECONDS,
) -> ResultsPage:
    """Loads one results page. Raises FetchStopped when it cannot be read."""
    listing, retries = load_with_retries(browser.page(), search_url(query, page_number), attempts, retry_max_wait)
    unique: dict[str, dict[str, Any]] = {}
    for ad in listing["ads"]:
        unique.setdefault(str(ad["id"]), normalize_ad(ad))
    result = ResultsPage(
        page_number=page_number,
        total_pages=int(listing.get("totalPages") or 1),
        total_elements=listing.get("totalElements"),
        visible_elements=listing.get("visibleElements"),
        ad_count=len(listing["ads"]),
        retries=retries,
        listings=list(unique.values()),
    )
    logger.info(
        "Page %d of %d: %d ads, %d unique (retries=%d)",
        page_number, result.total_pages, result.ad_count, len(result.listings), retries,
    )
    return result


def analyze_entry(
    browser: OlxBrowser, query: str, attempts: int = PAGE_ATTEMPTS, retry_max_wait: float = RETRY_MAX_WAIT_SECONDS
) -> ResultsPage:
    """Entry analysis: page 1, whose `total_pages` tells how many pages the search has."""
    result = fetch_results_page(browser, query, 1, attempts, retry_max_wait)
    logger.info(
        "Entry analysis for %r: %d pages, totalElements=%s, visibleElements=%s",
        query, result.total_pages, result.total_elements, result.visible_elements,
    )
    return result


def scrape_page(
    browser: OlxBrowser,
    query: str,
    page_number: int,
    attempts: int = PAGE_ATTEMPTS,
    retry_max_wait: float = RETRY_MAX_WAIT_SECONDS,
) -> ResultsPage:
    """One of pages 2..total_pages."""
    return fetch_results_page(browser, query, page_number, attempts, retry_max_wait)


def scrape(
    query: str,
    delay: float,
    max_pages: int | None,
    headed: bool,
    attempts: int = PAGE_ATTEMPTS,
    retry_max_wait: float = RETRY_MAX_WAIT_SECONDS,
) -> dict[str, Any]:
    """Every page of a search, one after another with `delay` between them (local CLI run)."""
    result: dict[str, Any] = {
        "query": query,
        "source_url": search_url(query, 1),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "complete": False,
        "error": None,
        "reported_total": None,
        "reported_visible": None,
        "total_pages": None,
        "pages_fetched": 0,
        "retries": 0,
        "listing_count": 0,
        "listings": [],
    }
    # Promoted ads repeat across pages, so listings are de-duplicated by OLX ID.
    seen: dict[str, dict[str, Any]] = {}
    with OlxBrowser(headed) as browser:
        try:
            page_number = 1
            while True:
                page = fetch_results_page(browser, query, page_number, attempts, retry_max_wait)
                result["retries"] += page.retries
                result["pages_fetched"] = page_number
                if page_number == 1:
                    result["reported_total"] = page.total_elements
                    result["reported_visible"] = page.visible_elements
                    result["total_pages"] = page.total_pages
                for listing in page.listings:
                    seen.setdefault(listing["olx_id"], listing)
                last_page = min(result["total_pages"] or page_number, max_pages or sys.maxsize)
                if page_number >= last_page or not page.ad_count:
                    break
                page_number += 1
                time.sleep(delay + random.uniform(0, PAGE_DELAY_JITTER_SECONDS))
            result["complete"] = True
        except FetchStopped as exc:
            logger.error("Stopped: %s", exc)
            result["error"] = str(exc)
        except Exception as exc:  # noqa: BLE001 - any failure stops the run; partial data is kept
            logger.exception("Stopped on unexpected error")
            result["error"] = f"{type(exc).__name__}: {exc}"

    result["listings"] = list(seen.values())
    result["listing_count"] = len(seen)
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    log_coverage(result, max_pages)
    return result


def log_coverage(result: dict[str, Any], max_pages: int | None) -> None:
    """Logs whether every results page OLX reported was read."""
    expected = min(result["total_pages"] or 0, max_pages or sys.maxsize)
    if result["pages_fetched"] < expected:
        logger.warning("Read %d of %d pages", result["pages_fetched"], expected)
    else:
        logger.info("Read all %d pages", result["pages_fetched"])
    logger.info(
        "%d unique listings; OLX reports totalElements=%s, visibleElements=%s",
        result["listing_count"],
        result["reported_total"],
        result["reported_visible"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", default="toaletki", help="OLX search query (default: toaletki)")
    parser.add_argument(
        "--delay",
        type=float,
        default=PAGE_DELAY_SECONDS,
        help=f"seconds to wait between pages, plus 0-{PAGE_DELAY_JITTER_SECONDS:g} s random (default: {PAGE_DELAY_SECONDS:g})",
    )
    parser.add_argument("--max-pages", type=int, default=None, help="stop after this many pages")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument(
        "--attempts", type=int, default=PAGE_ATTEMPTS, help=f"loads per page on 403/5xx/timeout (default: {PAGE_ATTEMPTS})"
    )
    parser.add_argument(
        "--retry-max-wait",
        type=float,
        default=RETRY_MAX_WAIT_SECONDS,
        help=f"longest random wait before loading a page again (default: {RETRY_MAX_WAIT_SECONDS:g})",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = scrape(args.query, args.delay, args.max_pages, args.headed, args.attempts, args.retry_max_wait)
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
