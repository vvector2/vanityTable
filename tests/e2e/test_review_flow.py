"""End-to-end: sign in, create a search, scan it, accept and reject, and check the decisions persist.

Every step checks the UI and, where it changes data, the LocalStack tables behind the API.
The fake OLX serves the three ads in fake_olx/fixtures/ads.json; the test does not depend on
the order in which they are shown.
"""

import re
from datetime import datetime

from playwright.sync_api import Locator, Page, expect

from conftest import LocalDb, fake_olx_requests, sign_in, step

SCAN_TIMEOUT_MS = 90_000


def tab(page: Page, label: str) -> Locator:
    return page.locator(".status-tabs").get_by_role("button", name=re.compile(rf"^{label}"))


def expect_counts(page: Page, new: int, accepted: int, rejected: int) -> None:
    expect(tab(page, "Nowe")).to_have_text(f"Nowe ({new})")
    expect(tab(page, "Zaakceptowane")).to_have_text(f"Zaakceptowane ({accepted})")
    expect(tab(page, "Odrzucone")).to_have_text(f"Odrzucone ({rejected})")


def expect_tab_titles(page: Page, label: str, titles: list[str]) -> None:
    tab(page, label).click()
    expect(tab(page, label)).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".listing-grid h2")).to_have_text(titles)


def review_title(page: Page) -> str:
    title = page.locator(".review-card h2")
    expect(title).to_be_visible()
    return title.inner_text()


def search_card(page: Page, title: str) -> Locator:
    return page.locator("article.search-card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_review_flow(page: Page, credentials: tuple[str, str], db: LocalDb, fixture_titles: set[str]) -> None:
    search_title = f"E2E {datetime.now():%Y-%m-%d %H:%M:%S}"

    with step("1. User signs in"):
        sign_in(page, *credentials)
        expect(page).not_to_have_url(re.compile(r"[?&](code|state)="))
        expect(page.get_by_role("heading", name="Toaletka finder")).to_be_visible()
        expect(page.get_by_role("button", name="Wyloguj")).to_be_visible()

    with step("2. User types a search and clicks create"):
        prompt = page.get_by_label("Czego szukasz?")
        prompt.fill(search_title)
        page.get_by_role("button", name="Szukaj").click()
        expect(prompt).to_have_value("")
        card = search_card(page, search_title)
        expect(card).to_be_visible()
        expect(card.locator(".chip")).to_have_text(["toaletka", "500–3000 zł"])
        expect(card.locator(".count-num")).to_have_text(["0", "0", "0"])

        searches = db.searches_titled(search_title)
        assert len(searches) == 1, f"expected one saved search, got {searches}"
        search_id = searches[0]["id"]
        assert searches[0]["criteria"]["keywords"] == ["toaletka"]
        assert searches[0]["status"] == "active"

    with step("3. User opens the search and starts the scan"):
        card.get_by_role("link", name="Otwórz ogłoszenia").click()
        expect(page).to_have_url(re.compile(rf"#/searches/{re.escape(search_id)}$"))
        expect(page.locator(".scan-text")).to_contain_text("Brak udanego skanu")
        expect_counts(page, 0, 0, 0)

        page.get_by_role("button", name="Skanuj teraz").click()
        expect(page.locator(".scan-text")).to_contain_text("Skan w toku")
        expect(page.locator(".scan-text")).to_contain_text("Ostatni skan:", timeout=SCAN_TIMEOUT_MS)
        expect_counts(page, 3, 0, 0)
        expect(page.locator(".pager-position")).to_have_text("1 z 3")
        assert review_title(page) in fixture_titles

        listings = db.listings_of(search_id)
        assert {item["title"] for item in listings} == fixture_titles
        assert {item["status"] for item in listings} == {"new"}
        jobs = db.scan_jobs_of(search_id)
        assert [job["status"] for job in jobs] == ["succeeded"], jobs
        assert fake_olx_requests() == {"/oferty/q-toaletka/": 1}

    with step("4. User accepts one listing and rejects another"):
        accepted = review_title(page)
        page.get_by_role("button", name="Akceptuj").click()
        expect_counts(page, 2, 1, 0)
        expect(page.locator(".review-card h2")).not_to_have_text(accepted)

        rejected = review_title(page)
        page.get_by_role("button", name="Odrzuć").click()
        expect_counts(page, 1, 1, 1)
        expect(page.locator(".review-card h2")).not_to_have_text(rejected)

        remaining = review_title(page)
        assert {accepted, rejected, remaining} == fixture_titles
        expect_tab_titles(page, "Zaakceptowane", [accepted])
        expect_tab_titles(page, "Odrzucone", [rejected])

        statuses = {item["title"]: item["status"] for item in db.listings_of(search_id)}
        assert statuses == {accepted: "saved", rejected: "rejected", remaining: "new"}

    with step("5. User goes back to the main page"):
        page.get_by_role("link", name="← Moje wyszukiwania").click()
        expect(page.get_by_label("Czego szukasz?")).to_be_visible()
        expect(search_card(page, search_title).locator(".count-num")).to_have_text(["1", "1", "1"])

    with step("6. User opens the same search again and the decisions are still there"):
        # A reload drops all React state, so what follows comes from the API.
        page.reload()
        card = search_card(page, search_title)
        expect(card.locator(".count-num")).to_have_text(["1", "1", "1"])
        card.get_by_role("link", name="Otwórz ogłoszenia").click()
        expect(page).to_have_url(re.compile(rf"#/searches/{re.escape(search_id)}$"))

        expect_counts(page, 1, 1, 1)
        expect(page.locator(".review-card h2")).to_have_text(remaining)
        expect(page.locator(".pager-position")).to_have_text("1 z 1")
        expect_tab_titles(page, "Zaakceptowane", [accepted])
        expect_tab_titles(page, "Odrzucone", [rejected])
        # Opening the search again must not scan OLX.
        assert fake_olx_requests() == {"/oferty/q-toaletka/": 1}
