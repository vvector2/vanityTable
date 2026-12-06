"""Scan jobs as the scan saga uses them (docs/feature/SyncScaling.Feature.md): POST /scan-job sends
ScanRequested to the orchestrator queue, PUT /scan-job/{id} records status, step and page count,
POST /scan-job/{id}/pages records pages idempotently. DynamoDB and SQS come from moto."""

import json
import os
from typing import Any

import boto3
import pytest
from conftest import REGION, StubVerifier, USER

from app.api_layer.auth import Principal

ALL_SCOPES = {"listings/read", "listings/decide", "listings/create", "searches/read", "searches/write"}


class PipelineVerifier(StubVerifier):
    """The UI's scopes plus the scan pipeline's listings/create."""

    def verify(self, token: str) -> Principal:
        return Principal(subject=USER, scopes=ALL_SCOPES)


@pytest.fixture
def queue_url(aws: None) -> str:
    url = boto3.client("sqs", region_name=REGION).create_queue(QueueName="scan-orchestrator")["QueueUrl"]
    os.environ["SCAN_QUEUE_URL"] = url
    yield url
    os.environ.pop("SCAN_QUEUE_URL", None)


@pytest.fixture
def api(queue_url: str) -> Any:
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    app.state.token_verifier = PipelineVerifier()
    return TestClient(app, headers={"Authorization": "Bearer test"})


def add_search(search_id: str = "s1") -> None:
    boto3.resource("dynamodb", region_name=REGION).Table("Searches").put_item(
        Item={
            "id": search_id,
            "userId": USER,
            "title": "Toaletka",
            "status": "active",
            "createdAt": "2026-12-01T00:00:00Z",
            "criteria": {"keywords": ["toaletka"]},
        }
    )


def queued(queue_url: str) -> list[dict[str, Any]]:
    response = boto3.client("sqs", region_name=REGION).receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10)
    return [json.loads(m["Body"]) for m in response.get("Messages", [])]


def start(api: Any, search_id: str = "s1") -> dict[str, Any]:
    response = api.post("/scan-job", json={"searchId": search_id})
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_start_sends_scan_requested_to_the_orchestrator_queue(api: Any, queue_url: str) -> None:
    add_search()
    job = start(api)
    assert job["status"] == "created" and job["pagesDone"] == 0 and job["totalPages"] is None
    assert queued(queue_url) == [{"type": "ScanRequested", "jobId": job["id"], "searchId": "s1"}]


def test_one_active_scan_per_search(api: Any) -> None:
    add_search("s1")
    add_search("s2")
    first = start(api, "s1")
    again = api.post("/scan-job", json={"searchId": "s1"})
    assert again.status_code == 200 and again.json()["id"] == first["id"]
    other = api.post("/scan-job", json={"searchId": "s2"})
    assert other.status_code == 201 and other.json()["id"] != first["id"]


def test_saga_progress_and_finish(api: Any) -> None:
    add_search()
    job_id = start(api)["id"]
    running = api.put(f"/scan-job/{job_id}", json={"status": "running", "step": "analyzing"})
    assert running.status_code == 200 and running.json()["step"] == "analyzing"

    pages = api.put(f"/scan-job/{job_id}", json={"totalPages": 3, "step": "scraping"})
    assert pages.json()["status"] == "running" and pages.json()["totalPages"] == 3

    api.post(f"/scan-job/{job_id}/pages", json={"page": 1, "outcome": "done", "matched": 5})
    twice = api.post(f"/scan-job/{job_id}/pages", json={"page": 1, "outcome": "done", "matched": 5})
    assert twice.json()["pagesDone"] == 1 and twice.json()["matchedCount"] == 5
    api.post(f"/scan-job/{job_id}/pages", json={"page": 2, "outcome": "failed", "error": "HTTP 403"})
    last = api.post(f"/scan-job/{job_id}/pages", json={"page": 3, "outcome": "done", "matched": 2}).json()
    assert (last["pagesDone"], last["pagesFailed"], last["matchedCount"]) == (2, 1, 7)

    done = api.put(f"/scan-job/{job_id}", json={"status": "failed", "error": "1 of 3 pages failed", "step": "done"})
    assert done.status_code == 200 and done.json()["finishedAt"]
    late = api.put(f"/scan-job/{job_id}", json={"status": "succeeded", "step": "done"})
    assert late.status_code == 409 and late.json()["error"] == "SCAN_JOB_FINISHED"
    assert api.get(f"/scan-job/{job_id}").json()["status"] == "failed"


def test_step_update_of_an_unknown_job_is_404(api: Any) -> None:
    assert api.put("/scan-job/nope", json={"totalPages": 2}).status_code == 404
    assert api.post("/scan-job/nope/pages", json={"page": 1, "outcome": "done"}).status_code == 404


def test_status_update_creates_an_unknown_job(api: Any) -> None:
    response = api.put("/scan-job/manual-1", json={"status": "running", "searchId": "s1", "step": "analyzing"})
    assert response.status_code == 200
    assert response.json()["searchId"] == "s1" and response.json()["status"] == "running"


@pytest.mark.parametrize(
    "body", [{"page": 0, "outcome": "done"}, {"page": 1, "outcome": "maybe"}, {"page": 1, "outcome": "done", "matched": -1}]
)
def test_bad_page_bodies_are_rejected(api: Any, body: dict[str, Any]) -> None:
    add_search()
    job_id = start(api)["id"]
    assert api.post(f"/scan-job/{job_id}/pages", json=body).status_code in (400, 422)
