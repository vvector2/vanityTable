"""/scan-job endpoints. See docs/domain.md, section Scan job.

Endpoints convert between DTOs and app.core classes; the handlers do the work.
"""

from typing import Annotated

from fastapi import APIRouter, Path, Response

from app.api_layer.dependencies import ScanJobs, ScanTriggerDep, Searches
from app.dto.scan_jobs import (
    LatestScanDto,
    RecordPageRequest,
    ReportScanJobRequest,
    ScanJobDto,
    StartScanJobRequest,
)
from app.endpoint.scopes import create, decide, read
from app.handlers import scan_jobs as handlers

# GET and POST "" are used by the UI; PUT and POST /pages by JobOrchestrator (the scan saga).
scan_job_router = APIRouter(prefix="/scan-job")


@scan_job_router.post(
    "", response_model=ScanJobDto, status_code=201, dependencies=[decide]
)
def start_scan_job(
    body: StartScanJobRequest,
    scan_jobs: ScanJobs,
    searches: Searches,
    trigger: ScanTriggerDep,
    response: Response,
) -> ScanJobDto:
    """Starts a scan of one search. While a scan of the same search is active it is returned
    instead (200)."""
    job, started = handlers.start(scan_jobs, searches, trigger, body.search_id)
    if not started:
        response.status_code = 200
    return ScanJobDto.from_core(job)


# Declared before /{job_id}, so "latest" is not read as a job id.
@scan_job_router.get("/latest", response_model=LatestScanDto, dependencies=[read])
def latest_scan(scan_jobs: ScanJobs) -> LatestScanDto:
    return LatestScanDto.from_core(handlers.latest(scan_jobs))


@scan_job_router.get("/{job_id}", response_model=ScanJobDto, dependencies=[read])
def get_scan_job(job_id: str, scan_jobs: ScanJobs) -> ScanJobDto:
    return ScanJobDto.from_core(handlers.get(scan_jobs, job_id))


@scan_job_router.put(
    "/{job_id}", response_model=ScanJobDto, dependencies=[create],
    responses={409: {"description": "SCAN_JOB_FINISHED: the job already succeeded or failed"}},
)
def report_scan_job(
    job_id: Annotated[str, Path(min_length=1, max_length=100)],
    body: ReportScanJobRequest,
    scan_jobs: ScanJobs,
) -> ScanJobDto:
    job = handlers.report(
        scan_jobs, job_id, body.status, body.error, body.search_id, body.total_pages, body.step
    )
    return ScanJobDto.from_core(job)


@scan_job_router.post("/{job_id}/pages", response_model=ScanJobDto, dependencies=[create])
def record_scan_page(
    job_id: Annotated[str, Path(min_length=1, max_length=100)],
    body: RecordPageRequest,
    scan_jobs: ScanJobs,
) -> ScanJobDto:
    """Records one results page as done or failed and returns the job with its progress."""
    return ScanJobDto.from_core(handlers.record_page(scan_jobs, job_id, body.page, body.outcome, body.matched))
