"""Scan job use cases behind the /scan-job endpoints. See docs/domain.md, section Scan job.

They take and return app.core classes."""

from app.api_layer.errors import ApiError
from app.core.scan_job import LatestScan, PageOutcome, ScanJob, ScanJobStatus, ScanStep
from app.infra.aws.scan_trigger import ScanTrigger, ScanTriggerFailed
from app.infra.db.scan_job_repository import ScanJobFinished, ScanJobNotFound, ScanJobRepository
from app.infra.db.search_repository import SearchRepository


def start(
    scan_jobs: ScanJobRepository, searches: SearchRepository, trigger: ScanTrigger, search_id: str
) -> tuple[ScanJob, bool]:
    """Starts a scan of one search and returns it with True. While a scan of the same search is
    active it is returned instead, with False. Scans of different searches may run at once; the
    load on OLX is capped by the scrapers' concurrency (docs/feature/SyncScaling.Feature.md)."""
    if not searches.exists(search_id):
        raise ApiError(404, "NOT_FOUND", f"Search {search_id} not found")
    active = scan_jobs.find_active(search_id)
    if active:
        return active, False
    job = scan_jobs.create(search_id)
    try:
        trigger.request_scan(job.id, search_id)
    except ScanTriggerFailed as error:
        scan_jobs.report(job.id, ScanJobStatus.FAILED, f"Could not start the scan: {error}")
        raise ApiError(502, "SCAN_NOT_STARTED", "Could not start the scan") from error
    return job, True


def latest(scan_jobs: ScanJobRepository) -> LatestScan:
    succeeded = scan_jobs.latest_succeeded()
    return LatestScan(
        last_success_at=succeeded.finished_at if succeeded else None,
        active_job=scan_jobs.find_active(),
    )


def get(scan_jobs: ScanJobRepository, job_id: str) -> ScanJob:
    try:
        return scan_jobs.get(job_id)
    except ScanJobNotFound:
        raise ApiError(404, "NOT_FOUND", f"Scan job {job_id} not found") from None


def report(
    scan_jobs: ScanJobRepository,
    job_id: str,
    status: ScanJobStatus | None,
    error: str | None,
    search_id: str | None,
    total_pages: int | None = None,
    step: ScanStep | None = None,
) -> ScanJob:
    """Status, saga step or page count from the orchestrator. Unknown ids are created when a
    status is given (scans started without the UI). A finished job is not changed: 409."""
    try:
        return scan_jobs.report(job_id, status, error, search_id, total_pages, step)
    except ScanJobFinished:
        raise ApiError(409, "SCAN_JOB_FINISHED", f"Scan job {job_id} is already finished") from None
    except ScanJobNotFound:
        raise ApiError(404, "NOT_FOUND", f"Scan job {job_id} not found") from None


def record_page(scan_jobs: ScanJobRepository, job_id: str, page: int, outcome: PageOutcome, matched: int) -> ScanJob:
    """One results page done or failed. Recording a page again changes nothing."""
    try:
        return scan_jobs.record_page(job_id, page, outcome, matched)
    except ScanJobNotFound:
        raise ApiError(404, "NOT_FOUND", f"Scan job {job_id} not found") from None
