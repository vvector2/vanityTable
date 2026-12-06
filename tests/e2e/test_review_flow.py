"""End-to-end: sign in, create a search with AI search, scan it, accept and reject, and check the
decisions persist.

Every step checks the UI and, where it changes data, the LocalStack tables and bucket behind the API.
The fake OLX serves the three ads in fake_olx/fixtures/ads.json, one per results page, so the scan
fans out into three pages scraped in parallel (docs/feature/SyncScaling.Feature.md); the test does
not depend on the order in which they are shown. The AI search model is the API's fake (AI_PROVIDER=fake in
docker-compose.yml): it always proposes the keyword "toaletka" and takes the last amount in the
messages as the maximum price, so Anthropic is never called.

Step 2 drives the AI search screen on Home: describe, answer the price question, add the
reference image, create.
"""

import base64
import json
import re

from playwright.sync_api import Locator, Page, expect

from conftest import API_URL, LocalDb, LocalS3, access_token, fake_olx_requests, sign_in, step

SCAN_TIMEOUT_MS = 90_000
# Every results page loaded exactly once: page 1 by the entry analysis, 2 and 3 by the fan-out.
SCANNED_PAGES = {"/oferty/q-toaletka/": 1, "/oferty/q-toaletka/?page=2": 1, "/oferty/q-toaletka/?page=3": 1}
# A 2 x 2 PNG as the search's reference image.
REFERENCE_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP4z8DwHwyBNAMDAwMDAwBMvgX7mv3dmwAAAABJRU5ErkJggg=="
)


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


def test_review_flow(
    page: Page, credentials: tuple[str, str], db: LocalDb, s3: LocalS3, fixture_titles: set[str]
) -> None:
    # Title proposed by the fake model; every run starts with empty tables.
    search_title = "Retro toaletka"

    with step("1. User signs in"):
        sign_in(page, *credentials)
        expect(page).not_to_have_url(re.compile(r"[?&](code|state)="))
        expect(page.get_by_role("heading", name="Toaletka finder")).to_be_visible()
        expect(page.get_by_role("button", name="Wyloguj")).to_be_visible()

    with step("2. User describes the search, answers the AI question and creates it with an image"):
        page.get_by_label("Czego szukasz?").fill("szukam retro toaletki")
        page.get_by_role("button", name="Szukaj").click()
        expect(page.locator(".chat-ai")).to_have_text(["Do jakiej kwoty szukasz?"])

        page.get_by_placeholder("Odpowiedz na pytanie").fill("do 600 zł")
        page.get_by_role("button", name="Odpowiedz").click()
        summary = page.locator(".criteria-summary")
        expect(summary.get_by_role("heading", name=search_title)).to_be_visible()
        expect(summary.locator(".chip")).to_have_text(["toaletka", "do 600 zł"])
        create_button = page.get_by_role("button", name="Utwórz wyszukiwanie")
        expect(create_button).to_be_disabled()
        assert sum(int(item["tokens"]) for item in db.usage()) > 0, "model tokens were not counted"

        # The API refuses a search without an image (the UI never sends one).
        search_part = json.dumps({"title": search_title, "criteria": {"keywords": ["toaletka"], "priceMax": 600}})
        without_image = page.request.post(
            f"{API_URL}/searches",
            headers={"Authorization": f"Bearer {access_token(page)}"},
            multipart={"search": search_part},
        )
        assert without_image.status == 400, without_image.text()
        assert db.searches_titled(search_title) == []

        page.locator(".image-drop input[type=file]").set_input_files(
            {"name": "toaletka.png", "mimeType": "image/png", "buffer": REFERENCE_PNG}
        )
        expect(page.get_by_alt_text("Wybrane zdjęcie")).to_be_visible()
        create_button.click()

        expect(page.get_by_label("Czego szukasz?")).to_have_value("")
        card = search_card(page, search_title)
        expect(card).to_be_visible()
        expect(card.locator(".chip")).to_have_text(["toaletka", "do 600 zł"])
        expect(card.locator(".count-num")).to_have_text(["0", "0", "0"])
        # The reference image loads from S3 (LocalStack) through its presigned URL.
        card_image = card.locator("img.search-card-image")
        expect(card_image).to_be_visible()
        page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=card_image.element_handle())

        searches = db.searches_titled(search_title)
        assert len(searches) == 1, f"expected one saved search, got {searches}"
        search_id = searches[0]["id"]
        assert searches[0]["criteria"]["keywords"] == ["toaletka"]
        assert int(searches[0]["criteria"]["priceMax"]) == 600
        assert searches[0]["status"] == "active"
        assert searches[0]["imageKey"] in s3.keys()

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
        assert int(jobs[0]["totalPages"]) == 3, jobs
        assert fake_olx_requests() == SCANNED_PAGES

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
        assert fake_olx_requests() == SCANNED_PAGES
