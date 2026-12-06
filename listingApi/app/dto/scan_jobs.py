"""Scan job request and response bodies. See docs/domain.md, section Scan job."""

from pydantic import Field, field_validator

from app.core.scan_job import LatestScan, PageOutcome, ScanJob, ScanJobStatus, ScanStep
from app.dto.common import CamelModel


class ScanJobDto(CamelModel):
    """A scan of one search. `created` or `running` for longer than 15 minutes is reported as `failed`."""

    id: str
    search_id: str | None = None
    status: ScanJobStatus
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    step: ScanStep | None = None
    # Results pages of the search; known after the entry analysis.
    total_pages: int | None = None
    # Pages read and pages that could not be read so far.
    pages_done: int = 0
    pages_failed: int = 0
    # Listings on the read pages that passed the criteria.
    matched_count: int = 0

    @classmethod
    def from_core(cls, job: ScanJob) -> "ScanJobDto":
        return cls(
            id=job.id,
            search_id=job.search_id,
            status=job.status,
            created_at=job.created_at,
            finished_at=job.finished_at,
            error=job.error,
            step=job.step,
            total_pages=job.total_pages,
            pages_done=len(job.pages_done),
            pages_failed=len(job.pages_failed),
            matched_count=job.matched_count,
        )


class StartScanJobRequest(CamelModel):
    """Sent by the UI: the search to scan. It must exist."""

    search_id: str = Field(min_length=1, max_length=100)


class LatestScanDto(CamelModel):
    # Finish time of the newest successful scan; None when none is kept (jobs expire after 3 days).
    last_success_at: str | None = None
    # Scan created or running, so a reloaded UI can keep waiting for it.
    active_job: ScanJobDto | None = None

    @classmethod
    def from_core(cls, latest: LatestScan) -> "LatestScanDto":
        return cls(
            last_success_at=latest.last_success_at,
            active_job=ScanJobDto.from_core(latest.active_job) if latest.active_job else None,
        )


class ReportScanJobRequest(CamelModel):
    """Sent by JobOrchestrator: a status, a saga step and/or the page count. `created` is set only
    by the API. A finished job is not changed (409 SCAN_JOB_FINISHED)."""

    status: ScanJobStatus | None = None
    error: str | None = Field(default=None, max_length=1000)
    # Names the search of a job the API did not create. Ignored when the job already has one.
    search_id: str | None = Field(default=None, min_length=1, max_length=100)
    total_pages: int | None = Field(default=None, ge=1)
    step: ScanStep | None = None

    @field_validator("status")
    @classmethod
    def not_created(cls, status: ScanJobStatus | None) -> ScanJobStatus | None:
        if status is ScanJobStatus.CREATED:
            raise ValueError("must be running, succeeded or failed")
        return status


class RecordPageRequest(CamelModel):
    """Sent by JobOrchestrator for each results page. Recording a page again changes nothing."""

    page: int = Field(ge=1)
    outcome: PageOutcome
    # Listings on the page that passed the criteria; counted once per page.
    matched: int = Field(default=0, ge=0)
    # Why a failed page failed; logged by the orchestrator, the job's error is set when it finishes.
    error: str | None = Field(default=None, max_length=1000)
