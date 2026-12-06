"""Settings read from environment variables. See docs/awsArchitecture.md, section Listings API on Lightsail."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    table_name: str
    # boto3 reads only AWS_DEFAULT_REGION outside Lambda, so AWS_REGION is passed explicitly.
    region: str | None
    # Cognito user pool that issues the access tokens, e.g. https://cognito-idp.<region>.amazonaws.com/<pool id>.
    cognito_issuer: str
    # Resource server identifier; scopes are <prefix>/read, /decide, /create and /admin.
    scope_prefix: str
    # Resource server of the searches; scopes are <prefix>/read and /write.
    searches_scope_prefix: str
    allowed_origins: list[str]
    scan_jobs_table_name: str
    searches_table_name: str
    # Orchestrator queue that POST /scan-job sends ScanRequested to. Unset: POST /scan-job only records the job.
    scan_queue_url: str | None
    usage_table_name: str
    # Private bucket for the searches' reference images.
    images_bucket: str
    # S3 address the browser opens presigned image URLs at, when it differs from the API's
    # (LocalStack in Docker Compose). Unset: the normal S3 address.
    images_public_endpoint_url: str | None
    # `anthropic` (default) or `fake`: hard-coded answers for local runs and the e2e test.
    ai_provider: str
    ai_model_id: str
    # SSM SecureString holding the Anthropic API key. ANTHROPIC_API_KEY, if set, wins (local runs).
    anthropic_key_parameter: str | None
    anthropic_api_key: str | None
    ai_daily_token_limit: int


def load_settings() -> Settings:
    cognito_issuer = os.environ.get("COGNITO_ISSUER", "")
    if not cognito_issuer:
        raise RuntimeError("COGNITO_ISSUER must be set")
    origins = os.environ.get("ALLOWED_ORIGINS", "")
    return Settings(
        table_name=os.environ.get("TABLE_NAME", "Listings"),
        region=os.environ.get("AWS_REGION") or None,
        cognito_issuer=cognito_issuer,
        scope_prefix=os.environ.get("COGNITO_SCOPE_PREFIX") or "listings",
        searches_scope_prefix=os.environ.get("COGNITO_SEARCHES_SCOPE_PREFIX") or "searches",
        allowed_origins=[o.strip() for o in origins.split(",") if o.strip()],
        scan_jobs_table_name=os.environ.get("SCAN_JOBS_TABLE_NAME", "ScanJobs"),
        searches_table_name=os.environ.get("SEARCHES_TABLE_NAME", "Searches"),
        scan_queue_url=os.environ.get("SCAN_QUEUE_URL") or None,
        usage_table_name=os.environ.get("USAGE_TABLE_NAME", "Usage"),
        images_bucket=os.environ.get("IMAGES_BUCKET", "toaletka-search-images"),
        images_public_endpoint_url=os.environ.get("IMAGES_PUBLIC_ENDPOINT_URL") or None,
        ai_provider=(os.environ.get("AI_PROVIDER") or "anthropic").lower(),
        ai_model_id=os.environ.get("AI_MODEL_ID") or "claude-haiku-5-5",
        anthropic_key_parameter=os.environ.get("ANTHROPIC_API_KEY_PARAMETER") or None,
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
        ai_daily_token_limit=int(os.environ.get("AI_DAILY_TOKEN_LIMIT") or 50_000),
    )
