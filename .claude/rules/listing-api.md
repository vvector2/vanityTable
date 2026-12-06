---
paths:
  - "listingApi/**"
---

# Listings API (FastAPI)

A request goes endpoint -> handler -> infra. Handlers and infra work with `app/core` classes; DTOs exist only at the endpoint edge (`to_core()` in, `from_core()` out).

## Folders under `listingApi/app/`

| Folder          | Holds                                                                                   |
| --------------- | --------------------------------------------------------------------------------------- |
| `endpoint/`     | FastAPI routers, one file per resource, and the scope checks                            |
| `handlers/`     | Use cases called by the routers; raise `ApiError`                                       |
| `core/`         | Domain classes and rules: plain dataclasses and enums. Imports nothing from other folders |
| `dto/`          | Request and response bodies only (camelCase JSON, validation)                           |
| `api_layer/`    | Token checks, error type and handlers, dependency wiring, OpenAPI shape                 |
| `infra/db/`     | Everything about the database: one DynamoDB repository per table (`<table>_repository.py`) |
| `infra/aws/`    | Every other AWS service, one subfolder or module per service: `s3/` (image store), `scan_trigger.py` (SQS message to the scan orchestrator) |
| `infra/ai/`     | Everything about the model: the `CriteriaModel` contract, the Anthropic client, the fake |
| `services/`     | Everything else that is not a domain rule or an external system: settings, image processing |

- New code goes in the folder whose row matches; do not put modules directly in `infra/`.
- A new DynamoDB table gets its repository in `infra/db/`. A new AWS service gets `infra/aws/<service>/` (`aws_lambda`, not `lambda`, which Python cannot import).
- A new model provider goes in `infra/ai/` and implements `CriteriaModel`. Tests and local runs use the fake (`AI_PROVIDER=fake`); never call the real model from tests.
- Tests live in `listingApi/tests/` (pytest, moto for AWS, a token stub). Run them with `pipenv run pytest` from `listingApi/`.
- After an API change, regenerate `docs/listingApiSwagger.json` with `app.openapi()` (`.claude/rules/docs.md`).
