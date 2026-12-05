"""FastAPI dependencies: the repositories and clients created at startup (app.main)."""

from typing import Annotated

from fastapi import Depends, Request

from app.infra.ai.criteria_model import CriteriaModel
from app.infra.aws.s3.image_store import ImageStore
from app.infra.aws.scan_trigger import ScanTrigger
from app.infra.db.listing_repository import ListingRepository
from app.infra.db.scan_job_repository import ScanJobRepository
from app.infra.db.search_repository import SearchRepository
from app.infra.db.usage_repository import UsageRepository


def get_repository(request: Request) -> ListingRepository:
    return request.app.state.repository


def get_scan_jobs(request: Request) -> ScanJobRepository:
    return request.app.state.scan_jobs


def get_scan_trigger(request: Request) -> ScanTrigger:
    return request.app.state.scan_trigger


def get_searches(request: Request) -> SearchRepository:
    return request.app.state.searches


def get_images(request: Request) -> ImageStore:
    return request.app.state.images


def get_usage(request: Request) -> UsageRepository:
    return request.app.state.usage


def get_criteria_model(request: Request) -> CriteriaModel:
    return request.app.state.criteria_model


Repository = Annotated[ListingRepository, Depends(get_repository)]
ScanJobs = Annotated[ScanJobRepository, Depends(get_scan_jobs)]
ScanTriggerDep = Annotated[ScanTrigger, Depends(get_scan_trigger)]
Searches = Annotated[SearchRepository, Depends(get_searches)]
Images = Annotated[ImageStore, Depends(get_images)]
Usage = Annotated[UsageRepository, Depends(get_usage)]
CriteriaModelDep = Annotated[CriteriaModel, Depends(get_criteria_model)]
