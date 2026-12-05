"""Shared settings and helpers for the end-to-end test.

The app runs in Docker Compose (tests/e2e/docker-compose.yml), started by scripts/local/e2e.ps1.
Sign-in uses the dev Cognito pool with your own dev user: put E2E_USERNAME and E2E_PASSWORD in
tests/e2e/.env (not committed; see .env.example). Environment variables win over the file.
"""

import json
import os
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import boto3
import pytest
from boto3.dynamodb.conditions import Attr
from playwright.sync_api import Page, expect

UI_URL = "http://localhost:5173/"
API_URL = "http://localhost:8000"
LOCALSTACK_URL = "http://localhost:4566"
FAKE_OLX_URL = "http://localhost:8081"
FIXTURE = Path(__file__).parent / "fake_olx" / "fixtures" / "ads.json"


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@pytest.fixture(scope="session")
def credentials() -> tuple[str, str]:
    file_values = read_env_file(Path(__file__).parent / ".env")
    username = os.environ.get("E2E_USERNAME") or file_values.get("E2E_USERNAME")
    password = os.environ.get("E2E_PASSWORD") or file_values.get("E2E_PASSWORD")
    if not username or not password:
        pytest.fail("Set E2E_USERNAME and E2E_PASSWORD in tests/e2e/.env (your dev Cognito user)")
    return username, password


@pytest.fixture(scope="session")
def fixture_titles() -> set[str]:
    ads = json.loads(FIXTURE.read_text(encoding="utf-8"))["ads"]
    return {ad["title"] for ad in ads}


class LocalDb:
    """Reads the LocalStack DynamoDB tables directly, to check what the UI did on the backend."""

    def __init__(self) -> None:
        self._db = boto3.resource(
            "dynamodb",
            endpoint_url=LOCALSTACK_URL,
            region_name="eu-central-1",
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )

    def _scan(self, table: str, condition: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {"FilterExpression": condition}
        while True:
            page = self._db.Table(table).scan(**kwargs)
            items.extend(page["Items"])
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def searches_titled(self, title: str) -> list[dict[str, Any]]:
        return self._scan("Searches", Attr("title").eq(title))

    def listings_of(self, search_id: str) -> list[dict[str, Any]]:
        return self._scan("Listings", Attr("searchId").eq(search_id))

    def scan_jobs_of(self, search_id: str) -> list[dict[str, Any]]:
        return self._scan("ScanJobs", Attr("searchId").eq(search_id))

    def usage(self) -> list[dict[str, Any]]:
        return self._scan("Usage", Attr("id").exists())


class LocalS3:
    """Reads the LocalStack bucket of the searches' reference images."""

    BUCKET = "toaletka-search-images"

    def __init__(self) -> None:
        self._s3 = boto3.client(
            "s3",
            endpoint_url=LOCALSTACK_URL,
            region_name="eu-central-1",
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )

    def keys(self, prefix: str = "searches/") -> list[str]:
        listed = self._s3.list_objects_v2(Bucket=self.BUCKET, Prefix=prefix)
        return [item["Key"] for item in listed.get("Contents", [])]


@pytest.fixture(scope="session")
def db() -> LocalDb:
    return LocalDb()


@pytest.fixture(scope="session")
def s3() -> LocalS3:
    return LocalS3()


def access_token(page: Page) -> str:
    """The signed-in UI's Cognito access token, from the oidc-client-ts session storage."""
    token = page.evaluate(
        """() => {
            const key = Object.keys(sessionStorage).find(k => k.startsWith("oidc.user:"));
            return key ? JSON.parse(sessionStorage.getItem(key)).access_token : null;
        }"""
    )
    assert token, "no access token in session storage; is the user signed in?"
    return token


def fake_olx_requests() -> dict[str, int]:
    """Results pages the fake OLX served since it started, per path."""
    with urllib.request.urlopen(f"{FAKE_OLX_URL}/_requests", timeout=5) as response:
        return json.loads(response.read())


@contextmanager
def step(name: str) -> Iterator[None]:
    """Names a scenario step, so a failure says which step broke."""
    print(f"\n==> {name}")
    try:
        yield
    except BaseException as error:
        error.add_note(f"Failed in step: {name}")
        raise


def sign_in(page: Page, username: str, password: str) -> None:
    """Opens the app and signs in on the Cognito hosted page (dev pool).

    The hosted page renders the form twice (desktop and mobile), so only visible fields are used.
    """
    page.goto(UI_URL)
    page.wait_for_url(lambda url: not url.startswith(UI_URL), timeout=30_000)
    page.locator("input[name='username']:visible").fill(username)
    page.locator("input[name='password']:visible").fill(password)
    page.locator("input[name='signInSubmitButton']:visible, button[type='submit']:visible").first.click()
    page.wait_for_url(f"{UI_URL}**", timeout=30_000)
    expect(page.get_by_label("Czego szukasz?")).to_be_visible(timeout=30_000)
