# Listings API

FastAPI backend for the Toaletka UI. Design: `docs/listingApiSwagger.json` and `docs/awsArchitecture.md`.

| Method | Path                    | Purpose                              |
| ------ | ----------------------- | ------------------------------------ |
| GET    | `/listings`             | Paged list for a tab, newest first   |
| PUT    | `/listings/{id}/status` | Set status (`new`/`saved`/`rejected`) |
| GET    | `/listings/counts`      | Count per status                     |
| POST   | `/listings`             | Add a new listing (sync job)         |
| DELETE | `/listings/{id}`        | Remove a listing (admin)             |
| GET    | `/searches`             | Searches with counts per status      |
| POST   | `/searches`             | Create a search (multipart: `search` JSON + `image`) |
| POST   | `/chat/search`          | AI search: criteria from the user's text |
| GET    | `/searches/{id}`        | One search                           |
| DELETE | `/searches/{id}`        | Delete a search and its listings     |
| GET    | `/health`               | Health check, no token               |

Every other endpoint needs `Authorization: Bearer <Cognito access token>` with the endpoint's scope (`listings/read`, `/decide`, `/create`, `/admin`, `searches/read`, `/write`; `/chat/search` takes `searches/write`); see `docs/awsArchitecture.md`, section Access. No token or an invalid one gives `401`, a missing scope `403`.

## Code layout

`app/main.py` builds the app; a request goes endpoint -> handler -> repository.

| Folder           | Holds                                                                  |
| ---------------- | ---------------------------------------------------------------------- |
| `app/endpoint/`  | FastAPI routers, one file per resource, plus the scope checks          |
| `app/handlers/`  | Use cases called by the routers; raise `ApiError` (404, 409, 502)      |
| `app/core/`      | Domain classes (plain dataclasses and enums): `Listing`, `Search`, `Criteria`, `ScanJob`, ... |
| `app/dto/`       | Request and response bodies only (camelCase JSON, validation)          |
| `app/infra/db/`  | DynamoDB repositories, one per table                                   |
| `app/infra/aws/` | Other AWS services: `s3/` image store, sync Lambda trigger             |
| `app/infra/ai/`  | The criteria model: contract, Anthropic client, fake                   |
| `app/services/`  | Settings and image processing                                          |
| `app/api_layer/` | Token checks, error type and handlers, dependency wiring               |

Handlers and repositories work only with `core` classes. Endpoints convert at the edge: a request DTO's `to_core()` goes in, a response DTO's `from_core()` comes out. DTOs may repeat core fields; that is on purpose. `core` imports nothing from the other folders. Folder rules: `.claude/rules/listing-api.md`.

## Run locally

`scripts\win\launch.cmd` does this with the dev Cognito pool. By hand:

```
pipenv install
$env:COGNITO_ISSUER="https://cognito-idp.eu-central-1.amazonaws.com/<pool id>"; $env:TABLE_NAME="Listings"; $env:AWS_REGION="eu-central-1"; $env:ALLOWED_ORIGINS="http://localhost:5173"
pipenv run uvicorn app.main:app --reload --port 8000
```

OpenAPI docs: http://localhost:8000/docs

AI search runs on the fake model locally (`AI_PROVIDER=fake`, hard-coded answers, no Anthropic calls). To try Claude, set `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` before starting.

## Tests

```
pipenv install --dev
pipenv run pytest
```

The tests run the app against moto (DynamoDB, S3) with the fake model and a token stub; no AWS or Anthropic access.

## Container

```
docker build --platform linux/amd64 -t listings-api .
docker run --rm -p 8000:8000 -e COGNITO_ISSUER=... -e TABLE_NAME=Listings -e AWS_REGION=eu-central-1 -e AWS_ACCESS_KEY_ID=... -e AWS_SECRET_ACCESS_KEY=... listings-api
```

## Settings

| Env variable                                  | Required | Default    |
| --------------------------------------------- | -------- | ---------- |
| `COGNITO_ISSUER` (user pool issuer URL)       | yes      | –          |
| `COGNITO_SCOPE_PREFIX`                        | no       | `listings` |
| `COGNITO_SEARCHES_SCOPE_PREFIX`               | no       | `searches` |
| `TABLE_NAME`                                  | no       | `Listings` |
| `SEARCHES_TABLE_NAME`                         | no       | `Searches` |
| `SCAN_JOBS_TABLE_NAME`                        | no       | `ScanJobs` |
| `USAGE_TABLE_NAME` (AI tokens per user and day) | no     | `Usage`    |
| `IMAGES_BUCKET` (search images)               | on AWS   | `toaletka-search-images` |
| `IMAGES_PUBLIC_ENDPOINT_URL` (S3 address for presigned URLs, LocalStack only) | no | normal S3 |
| `AI_PROVIDER` (`anthropic` or `fake`)         | no       | `anthropic` |
| `AI_MODEL_ID`                                 | no       | `claude-haiku-5-5` |
| `ANTHROPIC_API_KEY_PARAMETER` (SSM SecureString) | on AWS | none       |
| `ANTHROPIC_API_KEY` (wins over the parameter; local only) | no | none |
| `AI_DAILY_TOKEN_LIMIT`                        | no       | `50000`    |
| `ALLOWED_ORIGINS` (comma-separated)           | no       | none       |
| `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | on AWS | –  |
