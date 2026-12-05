"""Listings API for the Toaletka UI: app startup. API: docs/listingApiSwagger.json.

Run locally: uvicorn app.main:app --port 8000
"""

import os

import boto3
from botocore.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api_layer.auth import TokenVerifier
from app.api_layer.errors import register_error_handlers
from app.api_layer.openapi import install_openapi
from app.endpoint.chat import chat_router
from app.endpoint.health import health_router
from app.endpoint.listings import listings_router, listings_write_router
from app.endpoint.scan_jobs import scan_job_router
from app.endpoint.searches import searches_router
from app.infra.ai.anthropic_model import AnthropicCriteriaModel, ssm_key_loader
from app.infra.ai.criteria_model import CriteriaModel
from app.infra.ai.fake_model import FakeCriteriaModel
from app.infra.aws.s3.image_store import ImageStore
from app.infra.aws.scan_trigger import ScanTrigger
from app.infra.db.listing_repository import ListingRepository
from app.infra.db.scan_job_repository import ScanJobRepository
from app.infra.db.search_repository import SearchRepository
from app.infra.db.usage_repository import UsageRepository
from app.services.settings import Settings, load_settings


def create_criteria_model(settings: Settings) -> CriteriaModel:
    """`AI_PROVIDER=fake` gives hard-coded answers (local runs, e2e test); otherwise Claude."""
    if settings.ai_provider == "fake":
        return FakeCriteriaModel()
    if settings.ai_provider != "anthropic":
        raise RuntimeError(f"AI_PROVIDER must be anthropic or fake, not {settings.ai_provider}")
    if settings.anthropic_api_key:
        key = settings.anthropic_api_key
        return AnthropicCriteriaModel(settings.ai_model_id, lambda: key)
    ssm = boto3.client("ssm", region_name=settings.region)
    return AnthropicCriteriaModel(settings.ai_model_id, ssm_key_loader(ssm, settings.anthropic_key_parameter))


def create_app() -> FastAPI:
    settings = load_settings()

    app = FastAPI(title="Toaletka Listings API")
    app.state.settings = settings
    app.state.token_verifier = TokenVerifier(settings.cognito_issuer)
    dynamodb = boto3.resource("dynamodb", region_name=settings.region)
    app.state.repository = ListingRepository(dynamodb.Table(settings.table_name))
    app.state.scan_jobs = ScanJobRepository(dynamodb.Table(settings.scan_jobs_table_name))
    app.state.searches = SearchRepository(dynamodb.Table(settings.searches_table_name))
    app.state.usage = UsageRepository(dynamodb.Table(settings.usage_table_name))
    # Path-style URLs against LocalStack (local runs, e2e): bucket subdomains of its host do not resolve.
    local_s3 = os.environ.get("AWS_ENDPOINT_URL_S3") or os.environ.get("AWS_ENDPOINT_URL")
    s3_config = Config(s3={"addressing_style": "path"}) if local_s3 else None
    s3 = boto3.client("s3", region_name=settings.region, config=s3_config)
    presign_s3 = (
        boto3.client(
            "s3",
            region_name=settings.region,
            endpoint_url=settings.images_public_endpoint_url,
            config=Config(s3={"addressing_style": "path"}),
        )
        if settings.images_public_endpoint_url
        else None
    )
    app.state.images = ImageStore(s3, settings.images_bucket, presign_s3)
    app.state.criteria_model = create_criteria_model(settings)
    app.state.scan_trigger = ScanTrigger(
        boto3.client("lambda", region_name=settings.region), settings.scan_function_name
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "PUT", "POST", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(listings_router)
    app.include_router(listings_write_router)
    app.include_router(scan_job_router)
    app.include_router(searches_router)
    app.include_router(chat_router)
    install_openapi(app)
    return app


app = create_app()
