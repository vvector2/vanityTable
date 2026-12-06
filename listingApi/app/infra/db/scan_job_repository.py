"""DynamoDB access for scan jobs: one item per scan. See docs/domain.md, section Scan job.

The UI creates a job (`created`) with POST /scan-job; the API puts a ScanRequested message on
the orchestrator queue. JobOrchestrator then drives the job's saga through PUT /scan-job/{id}
(status, step, totalPages) and POST /scan-job/{id}/pages (one results page done or failed).

- `pagesDone` and `pagesFailed` are number sets: a page recorded twice is counted once, and
  its `matched` count is added only the first time.
- A finished job (succeeded or failed) is never changed by a status update again
  (ScanJobFinished), so concurrent orchestrator runs finish it once.

The timeout rule (still active after 15 minutes means failed) is in app.core.scan_job.
Items expire through DynamoDB TTL (`expiresAt`) after RETENTION.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from app.core.scan_job import ACTIVE, JOB_TIMEOUT, PageOutcome, ScanJob, ScanJobStatus, ScanStep

CREATED_INDEX = "kind-createdAt-index"
# Constant partition key of CREATED_INDEX, so all jobs can be read newest first.
KIND = "scan"
RETENTION = timedelta(days=3)


class ScanJobNotFound(Exception):
    pass


class ScanJobFinished(Exception):
    """The job already succeeded or failed; a late update is refused."""


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _pages(item: dict[str, Any], name: str) -> frozenset[int]:
    return frozenset(int(page) for page in item.get(name) or ())


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def to_scan_job(item: dict[str, Any], now: datetime) -> ScanJob:
    return ScanJob(
        id=item["id"],
        status=ScanJobStatus(item["status"]),
        created_at=item["createdAt"],
        finished_at=item.get("finishedAt"),
        error=item.get("error"),
        search_id=item.get("searchId"),
        step=ScanStep(item["step"]) if item.get("step") else None,
        total_pages=int(item["totalPages"]) if item.get("totalPages") is not None else None,
        pages_done=_pages(item, "pagesDone"),
        pages_failed=_pages(item, "pagesFailed"),
        matched_count=int(item.get("matchedCount") or 0),
    ).as_of(now)


class ScanJobRepository:
    def __init__(self, table: Any) -> None:
        self._table = table

    def _newest_first(self, **kwargs: Any) -> Iterator[dict[str, Any]]:
        paginator = self._table.meta.client.get_paginator("query")
        pages = paginator.paginate(
            TableName=self._table.name,
            IndexName=CREATED_INDEX,
            ScanIndexForward=False,
            **kwargs,
        )
        for page in pages:
            yield from page["Items"]

    def create(self, search_id: str, now: datetime | None = None) -> ScanJob:
        now = now or datetime.now(UTC)
        item = {
            "id": str(uuid.uuid4()),
            "searchId": search_id,
            "kind": KIND,
            "status": ScanJobStatus.CREATED.value,
            "createdAt": _iso(now),
            "expiresAt": int((now + RETENTION).timestamp()),
        }
        self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
        return to_scan_job(item, now)

    def get(self, job_id: str, now: datetime | None = None) -> ScanJob:
        item = self._table.get_item(Key={"id": job_id}).get("Item")
        if item is None:
            raise ScanJobNotFound(job_id)
        return to_scan_job(item, now or datetime.now(UTC))

    def report(
        self,
        job_id: str,
        status: ScanJobStatus | None = None,
        error: str | None = None,
        search_id: str | None = None,
        total_pages: int | None = None,
        step: ScanStep | None = None,
        now: datetime | None = None,
    ) -> ScanJob:
        """Records a status, saga step or page count from the orchestrator.

        An unknown id is created when a status is given (jobs started without the UI, e.g.
        quickSync). A search already stored on the job is kept. Raises ScanJobFinished when the
        job already succeeded or failed, and ScanJobNotFound for an unknown id without a status.
        """
        now = now or datetime.now(UTC)
        values: dict[str, Any] = {
            ":kind": KIND,
            ":now": _iso(now),
            ":expires": int((now + RETENTION).timestamp()),
            ":created": ScanJobStatus.CREATED.value,
            ":running": ScanJobStatus.RUNNING.value,
        }
        sets = [
            "kind = :kind",
            "createdAt = if_not_exists(createdAt, :now)",
            "expiresAt = if_not_exists(expiresAt, :expires)",
        ]
        removes = []
        if search_id:
            sets.append("searchId = if_not_exists(searchId, :searchId)")
            values[":searchId"] = search_id
        if total_pages is not None:
            sets.append("totalPages = :totalPages")
            values[":totalPages"] = total_pages
        if step is not None:
            sets.append("step = :step")
            values[":step"] = step.value
        if status is not None:
            sets.append("#status = :status")
            values[":status"] = status.value
            if status is ScanJobStatus.RUNNING:
                removes.append("finishedAt")
            else:
                sets.append("finishedAt = :now")
            if error and status is ScanJobStatus.FAILED:
                sets.append("#error = :error")
                values[":error"] = error
            else:
                removes.append("#error")
            condition = "attribute_not_exists(id) OR #status IN (:created, :running)"
        else:
            condition = "#status IN (:created, :running)"
        update = f"SET {', '.join(sets)}" + (f" REMOVE {', '.join(removes)}" if removes else "")
        names = {"#status": "status"}
        if status is not None:
            names["#error"] = "error"
        try:
            response = self._table.update_item(
                Key={"id": job_id},
                UpdateExpression=update,
                ConditionExpression=condition,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as error_:
            if not _conditional_failed(error_):
                raise
            self.get(job_id, now)  # raises ScanJobNotFound for an unknown id
            raise ScanJobFinished(job_id) from error_
        return to_scan_job(response["Attributes"], now)

    def record_page(
        self, job_id: str, page: int, outcome: PageOutcome, matched: int = 0, now: datetime | None = None
    ) -> ScanJob:
        """Adds one results page to `pagesDone` or `pagesFailed` and returns the job.

        Idempotent: a page already recorded (in either set) changes nothing, so a message
        delivered twice does not count its listings twice. Raises ScanJobNotFound.
        """
        now = now or datetime.now(UTC)
        target = "pagesDone" if outcome is PageOutcome.DONE else "pagesFailed"
        try:
            response = self._table.update_item(
                Key={"id": job_id},
                UpdateExpression=f"ADD {target} :page, matchedCount :matched",
                ConditionExpression=(
                    "attribute_exists(id) AND NOT contains(pagesDone, :number) AND NOT contains(pagesFailed, :number)"
                ),
                ExpressionAttributeValues={":page": {page}, ":number": page, ":matched": matched},
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if not _conditional_failed(error):
                raise
            return self.get(job_id, now)  # already recorded, or ScanJobNotFound
        return to_scan_job(response["Attributes"], now)

    def find_active(self, search_id: str | None = None, now: datetime | None = None) -> ScanJob | None:
        """Newest job created or running and not timed out, if any; of one search when given."""
        now = now or datetime.now(UTC)
        active = Attr("status").is_in([status.value for status in ACTIVE])
        items = self._newest_first(
            KeyConditionExpression=Key("kind").eq(KIND) & Key("createdAt").gt(_iso(now - JOB_TIMEOUT)),
            FilterExpression=active & Attr("searchId").eq(search_id) if search_id else active,
        )
        item = next(items, None)
        return to_scan_job(item, now) if item else None

    def latest_succeeded(self, now: datetime | None = None) -> ScanJob | None:
        items = self._newest_first(
            KeyConditionExpression=Key("kind").eq(KIND),
            FilterExpression=Attr("status").eq(ScanJobStatus.SUCCEEDED.value),
        )
        item = next(items, None)
        return to_scan_job(item, now or datetime.now(UTC)) if item else None
