# Toaletka: AWS architecture

Date: 2026-12-06 | Status: describes the stack; the scan pipeline (`feature/SyncScaling.Feature.md`) replaces the sync Lambda and is not yet deployed. Sections marked _(proposal)_ are not yet agreed.

The AWS components, what each does, and how they work together. Region `eu-central-1`. Entities: `domain.md`. Tables: `schema.md`. API: `listingApiSwagger.json`.

## Diagram

```
User --> Route 53 (optional) --> CloudFront --- /      --> S3 (React build)
  |                                   +-------- /api/* --> Lightsail: Listings API (FastAPI) --> DynamoDB
  +--> Cognito (sign-in, PKCE)                                   |     ^                        Listings
                                                                 |     |                        Searches
                                ScanRequested (SQS, manual scan) |     | REST + Bearer token    ScanJobs
                                                                 v     |
                                    Scan pipeline: JobOrchestrator, OlxScraper x4, ListingPublisher
                                    (Lambdas connected by SQS)   |  --> OLX (source adapter)
                                                                 |
                                         SSM (client secret) <---+---> Cognito (client credentials)

Listings API --> S3 (search images, private; UI gets presigned URLs)
             --> DynamoDB Usage (AI tokens per user and day)
             --> SSM (Anthropic API key) --> Anthropic API (Claude Haiku 5.5, AI search)
```

## Components

| Component                 | Role                                                                                         |
| ------------------------- | -------------------------------------------------------------------------------------------- |
| CloudFront                | Single entry point. `/` serves the UI from S3; `/api/*` goes to the Listings API with the prefix stripped (CloudFront function). Same origin, so no CORS. `PriceClass_100` |
| S3                        | Static React build. Private, read by CloudFront through OAC                                  |
| Route 53 + ACM            | Optional custom domain for CloudFront                                                        |
| Cognito user pool         | Sign-in for the one UI user (hand-made, no sign-up) and tokens for the machine clients. Two resource servers: `listings` and `searches` |
| Lightsail container service | Runs the Listings API (FastAPI, container `api`, port 8000). Always on, `nano`, scale 1     |
| IAM user `<name>-listings-api` | Lightsail has no task role, so the API signs AWS calls with this user's keys             |
| DynamoDB                  | Tables `Listings`, `Searches`, `ScanJobs`, `Usage` (`schema.md`)                             |
| S3 search images          | Private bucket `<name>-search-images-*` for the searches' reference images, written only by the API. The UI shows them through presigned URLs valid for 15 minutes |
| Anthropic API             | AI search (`POST /chat/search`): Claude Haiku 5.5 turns the user's text into criteria. Prepaid credits, auto-reload off. Only the user's text is sent (`feature/AiSearch.Feature.md`) |
| Scan pipeline Lambdas     | JobOrchestrator (256 MB, 60 s), OlxScraper (container with Chromium, 2048 MB, 360 s, at most 4 at once), ListingPublisher (256 MB, 60 s). Each triggered by its own queue (`feature/SyncScaling.Feature.md`) |
| SQS                       | Standard queues `orchestrator`, `scraper`, `publisher`, each with a dead-letter queue after 3 receives; visibility timeout 6 times the consumer's timeout |
| SSM Parameter Store       | Cognito client secrets of the scan pipeline and the admin client (SecureString); the Anthropic API key `/<name>/ai/anthropic-api-key` (SecureString, created by hand, never in Terraform). Later: fuzzy threshold and exceptions list |
| ECR                       | One repository each for the API image and the three scan pipeline images                     |
| CloudWatch Logs           | Scan pipeline Lambda logs (JSON), one log group each; retention set in Terraform             |

The scan pipeline never touches DynamoDB: all data, the scan job's state included, goes through the Listings API, so the API is the single owner of the tables.

## How they interact

### Browsing and deciding

1. The UI signs in with Cognito (authorization code flow with PKCE, no client secret).
2. The UI calls `/api/...` on CloudFront with the access token; CloudFront forwards to Lightsail.
3. The API checks the token (signature against the pool JWKS, expiry, issuer, `token_use=access`, scope) and reads or writes DynamoDB.

### AI search (creating a search)

1. The UI sends all the user's messages so far to `POST /chat/search` (no state is kept in the API).
2. The API reserves an estimate of the call's tokens in `Usage` with a conditional update (daily limit, `429` when over it, the model is not called), reads the Anthropic key from SSM on first use, and asks the model for criteria with a JSON schema.
3. The API corrects the reservation to the real token count and answers `Complete` (keywords and `priceMax` set; decided by the code) or `Incomplete` with one question. `503 AI_UNAVAILABLE` when the credits are used up or the key is missing, `502 MODEL_ERROR` when the call fails.
4. On `Complete` the UI sends `POST /searches` as multipart: the `search` JSON and the `image`. The API validates the image (format from content, 5 MB, 6000 px), resizes it to 1600 px JPEG without EXIF, stores it in S3 under `searches/<userId>/<searchId>.jpg`, then the search; if storing the search fails, the image is deleted.

### Manual scan

1. The UI calls `POST /scan-job` with a `searchId`. If that search already has an active scan, the API returns it.
2. The API creates the job in `ScanJobs` and sends `ScanRequested` to the orchestrator queue. If the send fails, the job is `failed` and the API answers `502 SCAN_NOT_STARTED`.
3. The scan saga runs (`feature/SyncScaling.Feature.md`, section 2). Each Lambda reads its client secret from SSM and gets a token from Cognito (client credentials). JobOrchestrator loads the search (`GET /searches/{id}`) and records the job's progress (`PUT /scan-job/{id}`, `POST /scan-job/{id}/pages`). OlxScraper loads page 1, then pages 2 to N in parallel, and checks the job (`GET /scan-job/{id}`) before each page. ListingPublisher uploads listings (`POST /listings`).
4. The UI polls `GET /scan-job/{id}` and refreshes the lists.

There is no scheduled scan; scans start from the UI only.

## Access (OAuth scopes)

| Caller (flow)                        | Scopes                                          |
| ------------------------------------ | ----------------------------------------------- |
| UI (code flow with PKCE)             | `listings/read`, `listings/decide`, `searches/read`, `searches/write` |
| Scan pipeline (client credentials)   | `listings/create`, `listings/read`, `searches/read` |
| Admin client (client credentials)    | `listings/admin`                                |

| Endpoints                                                                  | Scope             |
| -------------------------------------------------------------------------- | ----------------- |
| `GET /listings`, `/listings/counts`, `/scan-job/latest`, `/scan-job/{id}`  | `listings/read`   |
| `PUT /listings/{id}/status`, `POST /scan-job`                              | `listings/decide` |
| `POST /listings`, `PUT /scan-job/{id}`, `POST /scan-job/{id}/pages`        | `listings/create` |
| `DELETE /listings/{id}`                                                    | `listings/admin`  |
| `GET /searches`, `/searches/{id}`                                          | `searches/read`   |
| `POST /searches`, `DELETE /searches/{id}`, `POST /chat/search`             | `searches/write`  |
| `GET /health`                                                              | none              |

No token or an invalid one: `401 UNAUTHORIZED`. Valid token without the scope: `403 FORBIDDEN`.

## IAM permissions

| Principal                | Allowed                                                                                   |
| ------------------------ | ----------------------------------------------------------------------------------------- |
| API IAM user             | `Query`, `GetItem`, `UpdateItem`, `PutItem`, `DeleteItem`, `BatchWriteItem` on the three tables and their GSIs; `GetItem`, `UpdateItem` on `Usage`; `s3:PutObject`, `GetObject`, `DeleteObject` on `searches/*` of the image bucket; `ssm:GetParameter` on the Anthropic key; `sqs:SendMessage` on the orchestrator queue |
| Scan pipeline Lambda roles | One per Lambda: write its CloudWatch logs; `ssm:GetParameter` on the client secret; receive and delete on its own queue; `sqs:SendMessage` only on the queues it writes to (JobOrchestrator: scraper; OlxScraper: orchestrator, publisher) |
| Lightsail                | Pull the API image from ECR                                                               |

## Listings API on Lightsail

| Setting      | Value                                                                            |
| ------------ | -------------------------------------------------------------------------------- |
| Service      | `<name>-listings-api`, power `nano` (0.25 vCPU, 0.5 GB), scale 1                 |
| Cost         | About $7/month per environment                                                   |
| Health check | `GET /health`, `200`, every 10 s, timeout 5 s, healthy 2, unhealthy 3            |
| Scaling      | Manual only; no auto-scaling, no scale to zero                                   |

Environment variables: `TABLE_NAME`, `SEARCHES_TABLE_NAME`, `SCAN_JOBS_TABLE_NAME`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `SCAN_QUEUE_URL`, `ALLOWED_ORIGINS` (empty), `COGNITO_ISSUER`, `COGNITO_SCOPE_PREFIX`, `COGNITO_SEARCHES_SCOPE_PREFIX`, `USAGE_TABLE_NAME`, `IMAGES_BUCKET`, `AI_PROVIDER` (`anthropic`; `fake` in local runs and the e2e test), `AI_MODEL_ID` (Terraform `ai_model_id`, default `claude-haiku-5-5`), `ANTHROPIC_API_KEY_PARAMETER`.

## Scan pipeline

Saga, messages and AWS settings: `feature/SyncScaling.Feature.md`.

### Fetch rules

- Up to 4 results pages load at once across all scans (Terraform `scraper_concurrency`), a reasonable User-Agent.
- A random 0 to 5 s wait before each page load (`PAGE_JITTER_SECONDS`, Terraform `page_jitter_seconds`), no fixed delay between pages. At 0.5 to 1 s apart in one stream, OLX's CloudFront once answered 403 after about 6 pages; the higher block risk is accepted.
- At most `max_pages` pages per scan (Terraform, default all).
- The OLX query is the search's first keyword.

### Failure rules

- Captcha or HTTP 429 fails the whole job at once; scrapers drop the job's remaining pages.
- HTTP 403, 5xx, a timeout or a network error reloads the same page after a random 30 to 60 s, up to 3 attempts in all (`PAGE_ATTEMPTS`, `PAGE_RETRY_MAX_WAIT_SECONDS`); after the last failed attempt the page is `failed` and the job ends `failed` once all pages are in.
- A failed job touches no decisions. It is never restarted, and blocks are never circumvented.
- A message that keeps failing goes to its queue's dead-letter queue after 3 receives.
- Every failed response is logged with its status, headers, title and the start of its body, to tell a bot filter from an outage.
- A `409` from `POST /listings` means the listing is already known; it is not an error.

### Target flow _(proposal)_

1. Read the threshold and exceptions from SSM.
2. Per page: fetch candidates through the adapter.
3. Known listing: update `last_seen`, never the decision. Unknown: fetch the description if needed, apply the matching rules (`domain.md`), store as `new` or `filtered`.
4. If the fetch completed fully, mark known listings missing from the results as `expired`.

## Terraform

One root module (`infra/`), see `infra/README.md`.

| Module        | Resources                                                                                          |
| ------------- | -------------------------------------------------------------------------------------------------- |
| `common`      | DynamoDB tables (`Usage` included), search images bucket, Cognito user pool, domain, `listings` and `searches` resource servers, admin M2M client and its SSM secret, local UI client (localhost callbacks, dev only) |
| `frontend`    | S3 bucket, CloudFront (OAC, `/api/*` behavior, prefix-stripping function), optional ACM + Route 53, Cognito UI client |
| `listing_api` | ECR repository, Lightsail container service and deployment, IAM user and its keys                  |
| `scan_pipeline` | SQS queues and dead-letter queues; per Lambda an ECR repository, role, log group, function and event source mapping; Cognito M2M client, SSM secret |

- Remote state in an S3 bucket per account (`terraform-state-s3-vt-dev`, `terraform-state-s3-vt-prod`), created by hand, with S3 native locking.
- Terraform does not build code; the scripts in `scripts/` do.

## Environments

| Env    | AWS account                     | Settings                         |
| ------ | ------------------------------- | -------------------------------- |
| `dev`  | Own account in the organization | `infra/environments/dev.tfvars`  |
| `prod` | Own account in the organization | `infra/environments/prod.tfvars` |

The providers allow only the environment's own account (`allowed_account_ids`), so one environment cannot be applied to the other's account.

## CI/CD

GitHub Actions (`.github/workflows/`), AWS access over OIDC.

- In each account the GitHub OIDC provider and the role `github-actions-<env>` are created by hand, outside Terraform. The role trusts this repository's `master` branch (plan job) and its GitHub environment (apply job).
- **Pull requests:** Python lint, UI build, `terraform fmt` and `validate`, and the end-to-end test (`scripts/ci/e2e.sh`). No AWS access: the e2e test uses the `dev` Cognito pool with a CI test user and the `dev` scan pipeline client secret from repository secrets (`E2E_USERNAME`, `E2E_PASSWORD`, `SYNC_CLIENT_SECRET`). If Terraform recreates that client (still named `sync`), update the secret.
- **Push to `master`:** the same checks, then a `dev` deploy if they pass (off while `DEV_AUTO_DEPLOY=false`).
- **Manual:** deploy any ref to `dev` or `prod`; destroy either, after approval.
- **Every deploy:** the plan job builds and pushes the images and plans; the apply job waits for approval on the GitHub environment, applies that plan and uploads the UI.

Scripts: `scripts/local/` for your machine (`deploy.sh --env <env>`, `launch.ps1`, `quick-sync.ps1`, `e2e.ps1`), `scripts/ci/` for GitHub Actions (`plan.sh`, `apply.sh`, `e2e.sh`, `nuke-env.sh`), `scripts/lib/deploy-common.sh` shared by both. `nuke-env.sh` (the destroy workflow) keeps Cognito by default: the user pool and its users, the domain, the sync, admin and local clients and their secrets, so a redeploy needs no new users or secrets. `--hard` (workflow input `hard_delete`) removes everything.

## Risks

- **Lightsail is always on.** About $14/month for `dev` and `prod`, the largest fixed cost. Accepted for no cold starts.
- **One broad CI role.** The plan job runs without approval on every push to `master` and has full deploy rights. The gate is the required reviewer on the GitHub environment and branch protection. The plan artifact holds state values, secrets included, for one day.
- **AWS IP ranges.** Lambda requests come from data-center IPs, which OLX may block more often. Fallbacks: a small fetcher at home pushing to AWS, or a NAT Gateway with a fixed IP (costly, and it does not hide the data-center origin).
- **Silent failure.** No alerting; a broken scan shows as a `failed` job and a message in a dead-letter queue, or only as a stale "last sync" time in the UI.
- **Parallel OLX requests.** Up to 4 pages load at once (was one stream about 15 s apart), which raises the block risk. Accepted; lower `scraper_concurrency` if OLX blocks.
- **Model cost.** AI search is paid from prepaid Anthropic credits with auto-reload off, so it cannot cost more than was bought; the daily token limit per user (50,000) keeps one user from using them up. When they run out, AI search answers `503` and the rest of the app works.
- **IAM user keys.** The API's access key lives in the Terraform state, so the state bucket must stay private.
