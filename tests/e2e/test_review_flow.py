"""End-to-end: sign in, create a search with AI search, scan it, accept and reject, and check the
decisions persist.

Every step checks the UI and, where it changes data, the LocalStack tables and bucket behind the API.
The fake OLX serves the three ads in fake_olx/fixtures/ads.json; the test does not depend on
the order in which they are shown. The AI search model is the API's fake (AI_PROVIDER=fake in
docker-compose.yml): it always proposes the keyword "toaletka" and takes the last amount in the
messages as the maximum price, so Anthropic is never called.

Step 2 talks to the API directly with the signed-in UI's token (/chat/search, then the multipart
POST /searches with an image), because the UI does not have the AI search screens yet. When it
does, step 2 should drive them instead.
"""

import base64
import json
import re
from datetime import datetime

from playwright.sync_api import Locator, Page, expect

from conftest import API_URL, LocalDb, LocalS3, access_token, fake_olx_requests, sign_in, step

SCAN_TIMEOUT_MS = 90_000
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
    search_title = f"E2E {datetime.now():%Y-%m-%d %H:%M:%S}"

    with step("1. User signs in"):
        sign_in(page, *credentials)
        expect(page).not_to_have_url(re.compile(r"[?&](code|state)="))
        expect(page.get_by_role("heading", name="Toaletka finder")).to_be_visible()
        expect(page.get_by_role("button", name="Wyloguj")).to_be_visible()

    with step("2. User describes the search, answers the AI question and creates it with an image"):
        api = page.request
        headers = {"Authorization": f"Bearer {access_token(page)}"}

        first = api.post(f"{API_URL}/chat/search", headers=headers, data={"messages": ["szukam retro toaletki"]})
        assert first.status == 200, first.text()
        answer = first.json()
        assert answer["status"] == "Incomplete", answer
        assert answer["question"], answer
        assert answer["criteria"]["priceMax"] is None

        messages = ["szukam retro toaletki", "do 600 zł"]
        second = api.post(f"{API_URL}/chat/search", headers=headers, data={"messages": messages})
        assert second.status == 200, second.text()
        answer = second.json()
        assert answer["status"] == "Complete", answer
        assert answer["question"] is None
        assert answer["criteria"]["keywords"] == ["toaletka"]
        assert answer["criteria"]["priceMax"] == 600
        assert sum(int(item["tokens"]) for item in db.usage()) > 0, "model tokens were not counted"

        search_part = json.dumps({"title": search_title, "criteria": answer["criteria"]})
        without_image = api.post(f"{API_URL}/searches", headers=headers, multipart={"search": search_part})
        assert without_image.status == 400, without_image.text()
        assert db.searches_titled(search_title) == []

        created = api.post(
            f"{API_URL}/searches",
            headers=headers,
            multipart={
                "search": search_part,
                "image": {"name": "toaletka.png", "mimeType": "image/png", "buffer": REFERENCE_PNG},
            },
        )
        assert created.status == 201, created.text()
        search_id = created.json()["id"]
        image = api.get(created.json()["imageUrl"])
        assert image.status == 200, "the presigned image URL does not open"
        assert image.headers["content-type"] == "image/jpeg"

        searches = db.searches_titled(search_title)
        assert len(searches) == 1, f"expected one saved search, got {searches}"
        assert searches[0]["id"] == search_id
        assert searches[0]["criteria"]["keywords"] == ["toaletka"]
        assert int(searches[0]["criteria"]["priceMax"]) == 600
        assert searches[0]["status"] == "active"
        assert searches[0]["imageKey"] in s3.keys()

        page.reload()
        card = search_card(page, search_title)
        expect(card).to_be_visible()
        expect(card.locator(".chip")).to_have_text(["toaletka", "do 600 zł"])
        expect(card.locator(".count-num")).to_have_text(["0", "0", "0"])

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
