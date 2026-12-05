"""AI search backend: docs/feature/AiSearch.Feature.md, section 9 (acceptance criteria) and the
image and limit rules behind it. The model is the fake one (AI_PROVIDER=fake)."""

import io
import json
from typing import Any

import boto3
import pytest
from conftest import BUCKET, REGION, USER, image_bytes
from PIL import Image

from app.core.chat import ChatStatus, DraftCriteria, Extraction, result_of
from app.infra.ai.anthropic_model import ModelAnswer, to_extraction
from app.infra.ai.fake_model import FakeCriteriaModel
from app.services.image_processing import MAX_FILE_BYTES

VALID_SEARCH = {"title": "Retro toaletka", "criteria": {"keywords": ["toaletka"], "priceMax": 600}}


def create(client: Any, search: dict | str | None = None, image: bytes | None = None, name: str = "a.png") -> Any:
    data = {"search": search if isinstance(search, str) else json.dumps(search or VALID_SEARCH)}
    files = {"image": (name, image, "application/octet-stream")} if image is not None else None
    return client.post("/searches", data=data, files=files)


# 1. Text without a price gives Incomplete with a question; answering it gives Complete without one.
def test_chat_incomplete_then_complete(client: Any) -> None:
    first = client.post("/chat/search", json={"messages": ["szukam retro toaletki"]})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "Incomplete"
    assert body["question"] == "Do jakiej kwoty szukasz?"
    assert body["criteria"]["keywords"] == ["toaletka"]
    assert body["criteria"]["priceMax"] is None

    second = client.post("/chat/search", json={"messages": ["szukam retro toaletki", "do 600 zł"]})
    assert second.status_code == 200, second.text
    body = second.json()
    assert body == {
        "status": "Complete",
        "title": "Retro toaletka",
        "criteria": {
            "keywords": ["toaletka"],
            "excludeKeywords": [],
            "priceMin": None,
            "priceMax": 600,
            "location": None,
            "description": None,
        },
        "question": None,
    }


def test_status_is_decided_by_code_not_model() -> None:
    # The model says nothing is missing, but there is no price: still Incomplete, with a question.
    extraction = Extraction("T", DraftCriteria(keywords=["toaletka"]), None, 1, 1)
    result = result_of(extraction)
    assert result.status is ChatStatus.INCOMPLETE
    assert result.question == "Do jakiej kwoty szukasz?"
    # Complete drops any question the model added.
    extraction = Extraction("T", DraftCriteria(keywords=["toaletka"], price_max=500), "Coś jeszcze?", 1, 1)
    assert result_of(extraction).question is None


def test_model_answer_is_checked() -> None:
    answer = ModelAnswer.model_validate(
        {
            "title": "  Toaletka   retro ",
            "keywords": ["Toaletka", "x", "toaletka", "a" * 51],
            "excludeKeywords": [],
            "priceMin": 900,
            "priceMax": 500,
            "city": None,
            "radiusKm": None,
            "description": None,
            "question": None,
        }
    )
    extraction = to_extraction(answer, 10, 5)
    assert extraction.title == "Toaletka retro"
    assert extraction.criteria.keywords == ["toaletka"]
    assert extraction.criteria.price_min is None  # above priceMax, dropped
    assert extraction.criteria.price_max == 500


@pytest.mark.parametrize(
    "messages",
    [[], ["x" * 501], ["a"] * 6, [""]],
)
def test_chat_message_limits(client: Any, messages: list[str]) -> None:
    response = client.post("/chat/search", json={"messages": messages})
    assert response.status_code == 400
    assert response.json()["error"] == "VALIDATION_ERROR"


def test_chat_needs_token(client: Any) -> None:
    response = client.post("/chat/search", json={"messages": ["x"]}, headers={"Authorization": "Bearer bad"})
    assert response.status_code == 401


# 4. A user over the daily limit gets 429 and the model is not called.
def test_daily_limit(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    model = client.app.state.criteria_model
    original = model.extract
    monkeypatch.setattr(model, "extract", lambda messages: calls.append(messages) or original(messages))
    usage = boto3.resource("dynamodb", region_name=REGION).Table("Usage")

    response = client.post("/chat/search", json={"messages": ["toaletka do 300"]})
    assert response.status_code == 200
    # The reservation is corrected to the real count afterwards.
    [item] = usage.scan()["Items"]
    assert item["id"].startswith(f"{USER}#")
    per_call = FakeCriteriaModel.FAKE_INPUT_TOKENS + FakeCriteriaModel.FAKE_OUTPUT_TOKENS
    assert int(item["tokens"]) == per_call
    assert "expiresAt" in item

    usage.update_item(Key={"id": item["id"]}, UpdateExpression="SET tokens = :t", ExpressionAttributeValues={":t": 49_500})
    response = client.post("/chat/search", json={"messages": ["toaletka do 300"]})
    assert response.status_code == 429
    assert response.json()["error"] == "LIMIT_EXCEEDED"
    assert len(calls) == 1
    assert int(usage.get_item(Key={"id": item["id"]})["Item"]["tokens"]) == 49_500


def test_model_unavailable_gives_503_and_refunds(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.infra.ai.criteria_model import ModelFailed, ModelUnavailable

    usage = boto3.resource("dynamodb", region_name=REGION).Table("Usage")
    model = client.app.state.criteria_model

    def unavailable(messages: list[str]) -> Extraction:
        raise ModelUnavailable("no credits")

    monkeypatch.setattr(model, "extract", unavailable)
    response = client.post("/chat/search", json={"messages": ["toaletka"]})
    assert response.status_code == 503
    assert response.json()["error"] == "AI_UNAVAILABLE"

    def failed(messages: list[str]) -> Extraction:
        raise ModelFailed("boom")

    monkeypatch.setattr(model, "extract", failed)
    response = client.post("/chat/search", json={"messages": ["toaletka"]})
    assert response.status_code == 502
    assert response.json()["error"] == "MODEL_ERROR"
    [item] = usage.scan()["Items"]
    assert int(item["tokens"]) == 0


def test_create_search_with_image(client: Any, s3_keys: Any, searches_table: Any) -> None:
    response = create(client, image=image_bytes("PNG", (2400, 1200), exif=True))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["criteria"]["priceMax"] == 600
    assert body["imageUrl"].startswith("https://")
    key = f"searches/{USER}/{body['id']}.jpg"
    assert body["imageUrl"].split("?")[0].endswith(key)
    assert s3_keys() == [key]
    assert searches_table.get_item(Key={"id": body["id"]})["Item"]["imageKey"] == key

    stored = boto3.client("s3", region_name=REGION).get_object(Bucket=BUCKET, Key=key)["Body"].read()
    image = Image.open(io.BytesIO(stored))
    assert image.format == "JPEG"
    assert max(image.size) == 1600
    assert not image.getexif()

    listed = client.get("/searches").json()
    assert [s["id"] for s in listed] == [body["id"]]
    assert listed[0]["imageUrl"]
    assert client.get(f"/searches/{body['id']}").json()["imageUrl"]


def test_search_part_as_json_file(client: Any) -> None:
    # The UI appends the search JSON as a Blob, so it arrives as a file part.
    response = client.post(
        "/searches",
        files={
            "search": ("blob", json.dumps(VALID_SEARCH).encode(), "application/json"),
            "image": ("a.png", image_bytes(), "image/png"),
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["criteria"]["priceMax"] == 600


# 2. POST /searches without an image is rejected.
def test_create_search_without_image(client: Any, s3_keys: Any, searches_table: Any) -> None:
    response = create(client)
    assert response.status_code == 400
    assert response.json()["error"] == "VALIDATION_ERROR"
    assert s3_keys() == []
    assert searches_table.scan()["Items"] == []


# 3. A wrong format or a file over 5 MB is rejected; no image and no search are stored.
@pytest.mark.parametrize(
    ("data", "name", "status"),
    [
        (b"GIF89a" + b"\x00" * 100, "fake.png", 400),
        (image_bytes("GIF"), "real.gif", 400),
        (b"not an image at all", "x.jpg", 400),
        (image_bytes("PNG", (6001, 10)), "wide.png", 400),
        (b"\xff" * (MAX_FILE_BYTES + 1), "big.jpg", 413),
    ],
)
def test_bad_image_stores_nothing(
    client: Any, s3_keys: Any, searches_table: Any, data: bytes, name: str, status: int
) -> None:
    response = create(client, image=data, name=name)
    assert response.status_code == status, response.text
    assert s3_keys() == []
    assert searches_table.scan()["Items"] == []


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP"])
def test_other_formats_accepted(client: Any, fmt: str) -> None:
    assert create(client, image=image_bytes(fmt, (300, 200))).status_code == 201


# 5. A search cannot be created without a keyword, priceMax and an image.
@pytest.mark.parametrize(
    "search",
    [
        {"title": "T", "criteria": {"keywords": [], "priceMax": 600}},
        {"title": "T", "criteria": {"keywords": ["toaletka"]}},
        {"title": "T", "criteria": {"keywords": ["toaletka"], "priceMax": None}},
        "not json",
    ],
)
def test_create_search_needs_keyword_and_price(client: Any, s3_keys: Any, search: Any) -> None:
    response = create(client, search=search, image=image_bytes())
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "VALIDATION_ERROR"
    assert s3_keys() == []


def test_failed_search_save_deletes_image(client: Any, s3_keys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("DynamoDB down")

    monkeypatch.setattr(client.app.state.searches, "create", broken)
    with pytest.raises(RuntimeError):
        create(client, image=image_bytes())
    assert s3_keys() == []


def test_delete_search_deletes_image(client: Any, s3_keys: Any) -> None:
    search_id = create(client, image=image_bytes()).json()["id"]
    assert s3_keys()
    assert client.delete(f"/searches/{search_id}").status_code == 204
    assert s3_keys() == []
    assert client.get(f"/searches/{search_id}").status_code == 404


def test_older_search_without_image_or_price_reads(client: Any, searches_table: Any) -> None:
    searches_table.put_item(
        Item={
            "id": "old",
            "userId": USER,
            "title": "Old",
            "criteria": {"keywords": ["toaletka"]},
            "status": "active",
            "createdAt": "2026-11-01T00:00:00Z",
        }
    )
    body = client.get("/searches/old").json()
    assert body["imageUrl"] is None
    assert body["criteria"]["priceMax"] is None
    assert client.delete("/searches/old").status_code == 204


def test_openapi_documents_errors_and_multipart(client: Any) -> None:
    spec = client.get("/openapi.json").json()
    create_op = spec["paths"]["/searches"]["post"]
    assert "multipart/form-data" in create_op["requestBody"]["content"]
    assert {"400", "401", "403", "413"} <= set(create_op["responses"])
    chat = spec["paths"]["/chat/search"]["post"]
    assert {"429", "502", "503"} <= set(chat["responses"])
    assert all("422" not in op["responses"] for ops in spec["paths"].values() for op in ops.values())
