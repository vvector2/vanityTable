"""Environment settings shared by the scan pipeline Lambdas.

| Env variable                           | Meaning                                                    |
| -------------------------------------- | ---------------------------------------------------------- |
| `LISTING_API_URL`                      | Base URL of the Listings API (required)                    |
| `COGNITO_TOKEN_URL`                    | `<Cognito domain>/oauth2/token`                            |
| `COGNITO_CLIENT_ID`                    | The scan pipeline's machine client                         |
| `COGNITO_CLIENT_SECRET`                | Its secret, for local runs                                 |
| `COGNITO_CLIENT_SECRET_PARAMETER`      | SSM SecureString with the secret, when the above is empty  |
| `COGNITO_SCOPE`                        | Space-separated scopes                                     |
| `LISTING_API_TIMEOUT_SECONDS`          | Default 10                                                 |
| `LISTING_API_MAX_ATTEMPTS`             | Default 3                                                  |
| `LISTING_API_MAX_CONSECUTIVE_FAILURES` | Default 10 (circuit breaker of listing creates)            |
"""

import logging
import os

from sync_common.cognito_token import TokenProvider
from sync_common.listing_api_client import ListingApiClient


def setup_logging() -> None:
    """On AWS the runtime sets the level from the function's application_log_level
    (AWS_LAMBDA_LOG_LEVEL, JSON log format only); elsewhere default to INFO."""
    if not os.environ.get("AWS_LAMBDA_LOG_LEVEL"):
        logging.getLogger().setLevel(logging.INFO)


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} must be set")
    return value


def cognito_client_secret() -> str:
    """COGNITO_CLIENT_SECRET, or on AWS the SSM parameter named by COGNITO_CLIENT_SECRET_PARAMETER."""
    secret = os.environ.get("COGNITO_CLIENT_SECRET")
    if secret:
        return secret
    parameter = os.environ.get("COGNITO_CLIENT_SECRET_PARAMETER")
    if not parameter:
        raise RuntimeError("COGNITO_CLIENT_SECRET or COGNITO_CLIENT_SECRET_PARAMETER must be set")
    import boto3

    response = boto3.client("ssm").get_parameter(Name=parameter, WithDecryption=True)
    return response["Parameter"]["Value"]


def token_provider() -> TokenProvider:
    return TokenProvider(
        required("COGNITO_TOKEN_URL"),
        required("COGNITO_CLIENT_ID"),
        cognito_client_secret(),
        os.environ.get("COGNITO_SCOPE", "listings/create listings/read searches/read"),
    )


def api_client() -> ListingApiClient:
    return ListingApiClient(
        required("LISTING_API_URL"),
        token_provider(),
        timeout=float(os.environ.get("LISTING_API_TIMEOUT_SECONDS", 10)),
        max_attempts=int(os.environ.get("LISTING_API_MAX_ATTEMPTS", 3)),
        breaker_fail_max=int(os.environ.get("LISTING_API_MAX_CONSECUTIVE_FAILURES", 10)),
    )
