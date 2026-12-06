# Toaletka: Architecture

Date: 2026-10-31 | Status: draft, based on `mpv.md`; Saved Searches (`SeachCriteria.Feature.md`) added in sections 4 to 7 and 10; hosting, access, Terraform layout, environments (one AWS account each) and CI/CD decided; CI role created by hand per account; local and CI scripts split (`scripts/local`, `scripts/ci`); all API calls use Cognito tokens (API keys removed); manual scans take a `searchId` and the sync job loads that search by id; the end-to-end test runs in PR CI without AWS access; failed OLX pages are retried after 30 to 60 s (403, 5xx, timeouts; not 429 or captcha) and results pages are about 15 s apart, after OLX blocked faster paging. Sections marked _(proposal)_ are not yet agreed.

## 1. Decisions so far

| Area                   | Decision                                                                |
| ---------------------- | ----------------------------------------------------------------------- |
| Source                 | OLX public pages, fetched behind an adapter. Unreliability is accepted. |
| Hosting                | AWS. Sync is serverless (Lambda); the Listings API is an always-on Lightsail container |
| Backend                | Python: sync job on Lambda (container image), Listings API on FastAPI   |
| UI                     | Simple React app, mobile-friendly                                       |
| Persistence            | DynamoDB                                                                |
| Searches               | A `Searches` table holds each search and its criteria; listings carry a `searchId` |
| Access protection      | OAuth 2.0 with a Cognito user pool: one UI user (no self sign-up, code flow with PKCE), M2M clients (client credentials) for the sync job and for admin deletes. No API keys |
| Entry point            | CloudFront serves the UI at `/` and forwards `/api/*` to the Listings API. Route 53 custom domain optional |
| Infrastructure as code | Terraform, one root with modules `common`, `frontend`, `listing_api`, `sync_job` |
| Environments           | `dev` and `prod`, each in its own AWS account of the organization, with its own state bucket |
| CI/CD                  | GitHub Actions with AWS access over OIDC, one hand-made role `github-actions-<env>` per account. Every deploy is plan, approval, apply |
| Alerting               | None in MVP. Only the last successful sync time is shown in the UI.     |

## 2. Components

```
Users --> Route 53 (optional) --> CloudFront --- /      --> S3 (React build)
  |                                   +-------- /api/* --> Lightsail (Listings API, FastAPI) --> DynamoDB
  +--> Cognito (sign-in)                                        ^
                                                                | POST /listings
EventBridge (rate 30 min) --> Sync Lambda ----------------------+
                                  |--- token (client credentials) --> Cognito
                                  +--- fetches ---> OLX (via source adapter)
```

| Component                              | Responsibility                                                                                         |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| EventBridge rule                       | Triggers the sync Lambda with `rate(30 minutes)`; enabled in `prod`, disabled in `dev` (scans start from the UI) |
| Sync Lambda                            | Fetches listings, applies criteria, sends new listings to the Listings API (`POST /listings`)          |
| Source adapter (module in sync Lambda) | The only code that knows OLX. Returns normalized listings. Replaceable.                                |
| Listings API (Lightsail container)     | FastAPI. Lists listings by status, records decisions, accepts listings from the sync job. See `llstingApi.md` |
| DynamoDB                               | Listings, decisions, sync metadata                                                                     |
| Cognito user pool                      | UI sign-in (code flow with PKCE), the sync job's client credentials (scope `listings/create`) and the admin client (scope `listings/admin`) |
| SSM Parameter Store                    | Cognito client secrets of the sync job and the admin client; later fuzzy threshold, exceptions list, search settings |
| S3 + CloudFront (+ Route 53)           | Hosts the static React build; `/api/*` goes to the Listings API on the same origin                     |

## 3. Normalized listing (adapter contract) _(proposal)_

The adapter returns objects with: `olx_id`, `title`, `description` (may be absent until the listing page is fetched), `price` (number or null), `url`, `photo_urls[]`, `is_active`.

The rest of the app depends only on this shape, not on OLX.

## 4. Data model (DynamoDB)

The deployed table follows `llstingApi.md`, section DynamoDB:

- One table, pay-per-request, partition key `id` (UUIDv5 of `sourceId`, e.g. `olx:<olx_id>`).
- Listing attributes: `sourceId`, `title`, `price`, `currency`, `location`, `url`, `images`, `description`, `status`, `firstSeenAt`, `updatedAt`.
- `status` values: `new`, `saved` (accepted), `rejected`.
- GSI `status-firstSeenAt-index` (`status` + `firstSeenAt`) serves the "to review", accepted and rejected views, newest first.
- GSI `sourceId-index` (`sourceId`) for lookups by source ID. Uniqueness of `sourceId` comes from the derived `id`, not from the index.
- Photo links are stored, not copies. No seller personal data is stored.

Still open _(proposal, not in the table yet)_: `match_score`, `expired`, `last_seen`, `price_at_decision`, a `filtered` status for listings seen but not passing the criteria (avoids re-fetching descriptions, helps tune the threshold), and a sync metadata item holding `last_success_at`.

### Saved Searches data model

New table `Searches`: on-demand, partition key `id` (S, UUID).

| Attribute   | Notes                                              |
| ----------- | -------------------------------------------------- |
| `id`        | UUID                                               |
| `userId`    | Cognito `sub`; one user for now, kept for later    |
| `title`     | Shown on the home screen                           |
| `criteria`  | Map, see `SeachCriteria.Feature.md` section 4      |
| `status`    | `active` for now; pausing comes later              |
| `createdAt`, `updatedAt` | ISO-8601 UTC                          |

GSIs: `userId-createdAt-index` (home screen) and `status-createdAt-index` (the sync job reads the active searches).

Changes to the `Listings` table:

- New attribute `searchId`.
- `id` becomes a UUIDv5 of `searchId` + `:` + `sourceId`. The same ad in two searches is two items with independent statuses. A repeated POST for the same pair still returns `409`.
- New attribute `searchStatus` = `<searchId>#<status>`, rewritten on every status change. A GSI key is one attribute, so the composite is stored explicitly.
- GSI `searchStatus-firstSeenAt-index` replaces `status-firstSeenAt-index`. A tab is one query, newest first, as before.
- GSI `sourceId-index` stays and may now return one item per search.
- Counts per search: three GSI queries with `Select=COUNT`. Fine for a few searches.

## 5. Sync flow _(proposal)_

1. Read config from SSM (threshold, exceptions).
2. Fetch the candidate list through the adapter.
3. For each listing:
   - Known: update `last_seen`. Never overwrite `status` or the decision.
   - Unknown: fetch the description if needed, compute the fuzzy score, check active and photo criteria. Store as `new` if it passes, otherwise as `filtered`.
4. If the fetch completed fully, mark known listings missing from the results as `expired` (details depend on the spike).
5. Write `last_success_at` last, only if everything above succeeded.

With Saved Searches: steps 2 to 5 run once per search. A manual scan (`POST /scan-job` with a `searchId`) loads that one search by id (`GET /searches/{id}`); the scheduled run reads the active searches (`GET /searches?status=active`) and scans each. The OLX query is built from the criteria (for now the first keyword only; covering all keywords is open), and the "known" check uses the search and `sourceId` pair. `last_success_at` stays global and is written after all searches succeed. Until the sync scaling feature (queue, one request stream, cap on active searches), searches run one after another in one run, so keep active searches at 3 or fewer.

Failure rules:

- Captcha or HTTP 429 stops the run at once. HTTP 403, 5xx, a timeout or a network error reloads the same page after a random wait of 30 to 60 s, up to 3 attempts in all (`PAGE_ATTEMPTS`, `PAGE_RETRY_MAX_WAIT_SECONDS`); if the last attempt fails, the run stops. A stopped run marks nothing expired, touches no decisions and does not update `last_success_at`.
- The run is never restarted from the first page, and blocks are never circumvented.
- Every failed response is logged with its status, headers, title and the start of its body, to tell a bot filter from an outage.
- Fetch rules: one request stream, reasonable User-Agent, no parallelism, results pages about 15 s apart plus a random 0 to 5 s (`PAGE_DELAY_SECONDS`, Terraform `page_delay_seconds`). At 0.5 to 1 s apart, OLX's CloudFront answered 403 after about 6 pages.

## 6. Matching logic

- Split title and description into words, normalize case and diacritics.
- Compare each word to "toaletka" with a similarity score. The best score is stored as `match_score`.
- Pass if the score is at or above the threshold from SSM and the word is not on the exceptions list.
- Active and at least one photo are exact checks.
- Threshold is tuned empirically during testing. Starting bias: let more through.
- With Saved Searches: every word in `criteria.keywords` is compared as above and the best score is stored. A listing containing an `excludeKeywords` word is dropped. Price and location go into the OLX query and are checked again locally. Threshold and exceptions stay global.

## 7. API

The Listings API endpoints are defined in `llstingApi.md`: `GET /listings?status=new|saved|rejected`, `PUT /listings/{id}/status` (accept, reject, undo), `GET /listings/counts`, `POST /listings` (sync job), `DELETE /listings/{id}` (admin) and `GET /health`.

Still open _(proposal)_: an endpoint for `last_success_at` (functional requirement 7).

With Saved Searches (`llstingApi.md` is updated to match):

| Method | Path             | Description                                                              |
| ------ | ---------------- | ------------------------------------------------------------------------ |
| GET    | `/searches`      | List searches with counts per status; optional `status` filter           |
| POST   | `/searches`      | Create a search                                                          |
| GET    | `/searches/{id}` | One search, for the criteria view                                            |
| DELETE | `/searches/{id}` | Delete the search and its listings                                       |

- `GET /listings` and `GET /listings/counts` take a required `searchId`. `POST /listings` takes `searchId`. The `409` rule applies to the search and `sourceId` pair.
- New scopes: `searches/read` (UI and sync job) and `searches/write` (UI).
- No `PUT /searches/{id}` for now (no edit, no pause). To change the criteria, delete the search and create a new one.

Access: Cognito access tokens (`Authorization: Bearer`), validated by the API. Scopes `listings/read` and `listings/decide` (UI), `listings/create` (sync job), `listings/admin` (admin client). Endpoint mapping in `llstingApi.md`, section Auth.

## 8. Infrastructure (Terraform)

- One root module (`infra/`), deployed as two environments, `dev` and `prod`, each in its own AWS account of the organization. Each has its own state bucket in its account and its settings, account ID included, in `infra/environments/<env>.tfvars`. The providers allow only that account (`allowed_account_ids`), so one environment cannot be applied to the other's account. The stack that predates the split is `dev`. Each part of the app is a child module:

| Module        | Resources                                                                                          |
| ------------- | -------------------------------------------------------------------------------------------------- |
| `common`      | DynamoDB `Listings` table and GSI, `Searches` table, Cognito user pool, domain and `listings` resource server, admin M2M client and its SSM secret, local UI client (localhost callbacks, dev only) |
| `frontend`    | S3 bucket, CloudFront (OAC, `/api/*` behavior, prefix-stripping function), optional ACM + Route 53, Cognito UI client |
| `listing_api` | ECR repository, Lightsail container service and deployment, IAM user for DynamoDB, API keys        |
| `sync_job`    | ECR repository, Lambda (container image), EventBridge rule, Cognito M2M client, SSM secret |

- Remote state in an S3 bucket per account, created by hand before the environment's first apply, with S3 native locking (`terraform-state-s3-vt-dev`, `terraform-state-s3-vt-prod`).
- CI access is outside Terraform: in each account the GitHub OIDC provider and the role `github-actions-<env>` are created by hand.
- Terraform does not build code. Scripts in `scripts/` do, split by where they run:
  - `local/` (your machine, interactive): `deploy.sh --env <env>` builds and pushes both images, plans, asks and applies, then uploads the UI. `build-*-image.ps1` and `deploy-ui.ps1` do single steps; `launch.ps1` and `quick-sync.ps1` run the app locally. `e2e.ps1` runs the end-to-end test (`tests/e2e/`): the app in Docker Compose with a fake OLX serving fixture pages, Cognito from `dev`, a pytest + Playwright browser test against it. It needs no AWS credentials: the public dev Cognito settings are committed in `tests/e2e/dev-cognito.env`, and its only inputs are a dev pool user and the dev sync client secret.
  - `ci/` (GitHub Actions, never prompt): `plan.sh` and `apply.sh`, one per deploy job; `e2e.sh` runs the end-to-end test in the pull request checks; `nuke-env.sh` removes an environment, from the manual destroy workflow (with `--yes`) or from your machine. By default it keeps Cognito (user pool and users, domain, the sync, admin and local clients and their secrets) so a redeploy needs no new users or secrets; `--hard` (workflow input `hard_delete`) removes everything.
  - `lib/deploy-common.sh`: the deploy steps both use, so a local and a CI deploy do the same.
- CI/CD (`.github/workflows/`, setup in `infra/README.md`):
  - Pull requests: Python lint, UI build, `terraform fmt` and `validate`, and the end-to-end test (`scripts/ci/e2e.sh` on `ubuntu-24.04`). Still no AWS access: the end-to-end test signs in to the `dev` Cognito pool with a CI test user and gives the sync job the `dev` sync client secret, all three from repository secrets (`E2E_USERNAME`, `E2E_PASSWORD`, `SYNC_CLIENT_SECRET`). The CI user is a second, test-only user of the `dev` pool; the product still has one user. If Terraform recreates the sync client, update the secret.
  - A push to `master` runs the same CI checks first (`deploy-dev.yml` calls `ci.yml`) and deploys `dev` only if they pass (the deploy is switched off by the repository variable `DEV_AUTO_DEPLOY=false`; CI still runs). A manual workflow deploys any ref to `dev` or `prod`; another destroys either, after approval.
  - Each deploy assumes `github-actions-<env>` in the environment's own account (ARN built from its tfvars). The plan job builds and pushes the images (creating the ECR repositories on the first run) and plans. The apply job waits for approval on the GitHub environment, then applies that plan with the same role and uploads the UI.
  - The role trusts this repository's `master` branch (plan job) and its GitHub environment (apply job). Since the role exists before Terraform runs, CI can deploy an empty account.

## 9. Risks specific to this architecture

- **Lightsail is always on.** About $7/month (nano) per environment, so about $14/month for `dev` and `prod`, the largest fixed cost. Accepted for no cold starts.
- **One broad CI role.** Plan and apply use the same role, so the plan job, which runs without approval on every push to `master`, has full deploy rights. The real gate is the required reviewer on the GitHub environment and branch protection on `master`. The role is hand-made, so it is not reviewed in code. The plan artifact holds state values, secrets included, and is kept for one day.
- **AWS IP ranges.** Lambda requests come from data-center IPs, which OLX may challenge or block more often than a home connection. The spike must run from Lambda, not a laptop. Fallbacks: a small fetcher at home pushing data to AWS, or a fixed IP via NAT Gateway (costs much more than the rest of the stack and does not hide the data-center origin).
- **JavaScript-rendered pages.** If OLX pages need a headless browser, Lambda packaging gets heavier. The spike will show whether this is needed.
- **Silent failure.** With no alerting, a broken sync is noticed only by a stale timestamp in the UI.
- **More searches, more OLX requests.** Every active search adds pages to the single request stream, which raises the block risk and the run time. The sync scaling feature handles it; the interim limit is in section 5.

## 10. Open items

- **Spike results** (pending) decide: query scope versus fuzzy search, how to get descriptions, and how listing activity is detected.
- **First-run behavior:** all existing matches go to review, or sort by newest.
- **Saved Searches:** how OLX takes price and location in the query (spike); multiple users (`userId` is kept in the model). Edit and pause (`PUT /searches/{id}`) come later.

## 11. Next steps

1. Run the spike from Lambda.
2. Confirm the data model and sync flow against the spike results.
3. `dev` has its state bucket, OIDC provider and `github-actions-dev` role; set up the GitHub environments and deploy it through CI. For `prod`, create the same by hand (`terraform-state-s3-vt-prod`, `github-actions-prod`), see `infra/README.md`.
4. ~~Validate Cognito tokens in the Listings API and use client credentials in the sync job; drop the API keys~~: done.
5. Saved Searches: update `llstingApi.md` (see sections 4 to 7); the feature is described in `SeachCriteria.Feature.md`.
