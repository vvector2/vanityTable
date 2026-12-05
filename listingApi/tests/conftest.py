"""Test app: DynamoDB and S3 from moto, the fake criteria model, and a token stub.

Run from listingApi/: pipenv run pytest
"""

import io
import os
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from PIL import Image

from app.api_layer.auth import InvalidToken, Principal

REGION = "eu-central-1"
BUCKET = "test-search-images"
USER = "user-1"
SCOPES = {"listings/read", "listings/decide", "searches/read", "searches/write"}


class StubVerifier:
    """Any token is the test user with all UI scopes; "bad" is rejected."""

    def verify(self, token: str) -> Principal:
        if token == "bad":
            raise InvalidToken("bad")
        return Principal(subject=USER, scopes=SCOPES)


def _create_table(dynamodb: Any, name: str, indexes: list[tuple[str, str, str | None]] = ()) -> None:
    attributes = {"id"}
    gsis = []
    for index, hash_key, range_key in indexes:
        schema = [{"AttributeName": hash_key, "KeyType": "HASH"}]
        attributes.add(hash_key)
        if range_key:
            schema.append({"AttributeName": range_key, "KeyType": "RANGE"})
            attributes.add(range_key)
        gsis.append({"IndexName": index, "KeySchema": schema, "Projection": {"ProjectionType": "ALL"}})
    kwargs: dict[str, Any] = {"GlobalSecondaryIndexes": gsis} if gsis else {}
    dynamodb.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in sorted(attributes)],
        **kwargs,
    )


@pytest.fixture
def aws() -> Iterator[None]:
    env = {
        "COGNITO_ISSUER": "https://issuer.example",
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "IMAGES_BUCKET": BUCKET,
        "AI_PROVIDER": "fake",
        "AI_DAILY_TOKEN_LIMIT": "50000",
    }
    old = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    with mock_aws():
        dynamodb = boto3.client("dynamodb", region_name=REGION)
        _create_table(dynamodb, "Listings", [("searchStatus-firstSeenAt-index", "searchStatus", "firstSeenAt")])
        _create_table(
            dynamodb,
            "Searches",
            [("userId-createdAt-index", "userId", "createdAt"), ("status-createdAt-index", "status", "createdAt")],
        )
        _create_table(dynamodb, "ScanJobs", [("kind-createdAt-index", "kind", "createdAt")])
        _create_table(dynamodb, "Usage")
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        yield
    for key, value in old.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture
def client(aws: None) -> TestClient:
    from app.main import create_app

    app = create_app()
    app.state.token_verifier = StubVerifier()
    return TestClient(app, headers={"Authorization": "Bearer test"})


@pytest.fixture
def s3_keys(aws: None) -> Any:
    def keys() -> list[str]:
        listed = boto3.client("s3", region_name=REGION).list_objects_v2(Bucket=BUCKET)
        return [item["Key"] for item in listed.get("Contents", [])]

    return keys


@pytest.fixture
def searches_table(aws: None) -> Any:
    return boto3.resource("dynamodb", region_name=REGION).Table("Searches")


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (2400, 1200), exif: bool = False) -> bytes:
    image = Image.new("RGB", size, (200, 150, 100))
    out = io.BytesIO()
    kwargs: dict[str, Any] = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "TestCamera"  # Make
        kwargs["exif"] = data.tobytes()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()
