"""OpenAPI document of the app, as published in docs/listingApiSwagger.json.

FastAPI's default describes validation errors as 422 HTTPValidationError; this API answers them
with 400 ErrorDto (app.api_layer.errors), and every endpoint but /health needs a Cognito token.
Regenerate the docs file with app.openapi() after API changes (.claude/rules/docs.md).
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.dto.common import ErrorDto
from app.dto.searches import CreateSearchRequest

DESCRIPTION = (
    "Generated from the FastAPI app (listingApi/app). Regenerate after API changes. Auth: Cognito access token, "
    "Authorization: Bearer; scopes per endpoint in docs/awsArchitecture.md, section Access."
)
COMMON_ERRORS = {
    "400": "Invalid parameters or body (VALIDATION_ERROR)",
    "401": "Missing or invalid token",
    "403": "Token lacks the scope",
}
# Extra error answers of single endpoints: (path, method) -> {status: description}.
EXTRA_ERRORS = {
    ("/searches", "post"): {"413": "Image larger than 5 MB (PAYLOAD_TOO_LARGE)"},
    ("/chat/search", "post"): {
        "429": "Daily AI token limit reached; the model was not called (LIMIT_EXCEEDED)",
        "502": "The model call failed (MODEL_ERROR)",
        "503": "AI search unavailable, e.g. no credits left (AI_UNAVAILABLE)",
    },
}
PUBLIC_PATHS = {"/health"}


def _error(description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorDto"}}}}


def install_openapi(app: FastAPI) -> None:
    def openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        schema["info"]["description"] = DESCRIPTION
        schema["servers"] = [{"url": "/api", "description": "Behind CloudFront (the /api prefix is stripped)"}]
        schemas = schema["components"]["schemas"]
        schemas.pop("HTTPValidationError", None)
        schemas.pop("ValidationError", None)
        schemas["ErrorDto"] = ErrorDto.model_json_schema(by_alias=True)
        # The `search` part of the multipart POST /searches is this JSON.
        schemas["CreateSearchRequest"] = CreateSearchRequest.model_json_schema(
            by_alias=True, ref_template="#/components/schemas/{model}"
        )
        schemas["CreateSearchRequest"].pop("$defs", None)
        schema["components"]["securitySchemes"] = {
            "cognito": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
                "description": "Cognito access token. 401 UNAUTHORIZED without a valid token, 403 FORBIDDEN without the scope.",
            }
        }
        for path, operations in schema["paths"].items():
            for method, operation in operations.items():
                if path in PUBLIC_PATHS:
                    continue
                responses = operation["responses"]
                responses.pop("422", None)
                for status, description in {**COMMON_ERRORS, **EXTRA_ERRORS.get((path, method), {})}.items():
                    responses[status] = _error(description)
                operation["security"] = [{"cognito": []}]
        app.openapi_schema = schema
        return schema

    app.openapi = openapi
