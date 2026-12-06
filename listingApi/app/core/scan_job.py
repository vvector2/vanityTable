"""Scan job domain model: one per scan of one search, and the state of its saga.

See docs/domain.md (section Scan job) and docs/feature/SyncScaling.Feature.md.

The JobOrchestrator Lambda drives the job: `running` with step `analyzing`, then `totalPages` and
step `scraping`, one recorded page per results page, and `succeeded` or `failed` (step `done`)
once every page is in. Pages are sets, so a message delivered twice is counted once.

A job still `created` or `running` after JOB_TIMEOUT is reported as `failed`: its saga stalled.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum


class ScanJobStatus(StrEnum):
    # Set by POST /scan-job; the orchestrator has not picked the job up yet.
    CREATED = "created"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ScanStep(StrEnum):
    # Page 1 is being loaded to learn how many pages the search has.
    ANALYZING = "analyzing"
    # Pages 2..totalPages are being scraped in parallel.
    SCRAPING = "scraping"
    DONE = "done"


class PageOutcome(StrEnum):
    DONE = "done"
    FAILED = "failed"


JOB_TIMEOUT = timedelta(minutes=15)
# Not finished yet: blocks a new scan of the same search until it ends or times out.
ACTIVE = (ScanJobStatus.CREATED, ScanJobStatus.RUNNING)
TIMED_OUT_ERROR = "No result within 15 minutes"


@dataclass(frozen=True)
class ScanJob:
    id: str
    status: ScanJobStatus
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    # The search the job scans; None for jobs older than this field.
    search_id: str | None = None
    step: ScanStep | None = None
    # Known after the entry analysis.
    total_pages: int | None = None
    pages_done: frozenset[int] = field(default_factory=frozenset)
    pages_failed: frozenset[int] = field(default_factory=frozenset)
    # Listings found on the recorded pages that passed the criteria.
    matched_count: int = 0

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE

    @property
    def all_pages_in(self) -> bool:
        return bool(self.total_pages) and len(self.pages_done | self.pages_failed) >= self.total_pages

    def as_of(self, now: datetime) -> "ScanJob":
        """The job as seen at `now`: still active after JOB_TIMEOUT means it failed."""
        if self.is_active and datetime.fromisoformat(self.created_at) <= now - JOB_TIMEOUT:
            return replace(self, status=ScanJobStatus.FAILED, error=TIMED_OUT_ERROR)
        return self


@dataclass(frozen=True)
class LatestScan:
    # Finish time of the newest successful scan; None when none is kept (jobs expire after 3 days).
    last_success_at: str | None
    # Scan created or running, so a reloaded UI can keep waiting for it.
    active_job: ScanJob | None
