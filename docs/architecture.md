# Toaletka: Architecture

Date: 2026-12-05 | Status: split into topic files (below); this file keeps the decisions, open items and next steps. Sections marked _(proposal)_ are not yet agreed.

## Documents

| File                                  | Content                                                                 |
| ------------------------------------- | ----------------------------------------------------------------------- |
| `domain.md`                           | Entities (search, criteria, listing, scan job), their meaning, key properties, lifecycle and matching rules |
| `awsArchitecture.md`                  | AWS components, how they interact, access scopes, IAM, sync rules, Terraform, environments, CI/CD, risks |
| `schema.md`                           | DynamoDB tables, attributes, GSIs and access patterns                   |
| `listingApiSwagger.json`              | OpenAPI spec of the Listings API, generated from the FastAPI app        |
| `feature/`                            | Accepted feature specs: `mpv.md` (MVP), `SeachCriteria.Feature.md`, `AiSearch.Feature.md` (done), `llstingApi.md` (archived) |

## Decisions so far

| Area                   | Decision                                                                |
| ---------------------- | ----------------------------------------------------------------------- |
| Source                 | OLX public pages, fetched behind an adapter. Unreliability is accepted. |
| Hosting                | AWS. Sync is serverless (Lambda); the Listings API is an always-on Lightsail container |
| Backend                | Python: sync job on Lambda (container image), Listings API on FastAPI   |
| UI                     | Simple React app, mobile-friendly                                       |
| Persistence            | DynamoDB, written only by the Listings API                              |
| Searches               | A `Searches` table holds each search and its criteria; listings carry a `searchId` |
| AI search              | Criteria from free text by Claude Haiku 5.5 (Anthropic API, prepaid credits, key in SSM), a daily token limit per user in a `Usage` table, one reference image per search in a private S3 bucket (`feature/AiSearch.Feature.md`). Done (backend and UI) |
| Access protection      | OAuth 2.0 with a Cognito user pool: one UI user (no self sign-up, code flow with PKCE), M2M clients (client credentials) for the sync job and for admin deletes. No API keys |
| Entry point            | CloudFront serves the UI at `/` and forwards `/api/*` to the Listings API. Route 53 custom domain optional |
| Infrastructure as code | Terraform, one root with modules `common`, `frontend`, `listing_api`, `sync_job` |
| Environments           | `dev` and `prod`, each in its own AWS account of the organization, with its own state bucket |
| CI/CD                  | GitHub Actions with AWS access over OIDC, one hand-made role `github-actions-<env>` per account. Every deploy is plan, approval, apply |
| Alerting               | None in MVP. Only the last successful sync time is shown in the UI.     |

## Open items

- **Spike results** (pending) decide: query scope versus fuzzy search, how to get descriptions, and how listing activity is detected. The spike must run from Lambda, not a laptop.
- **First-run behavior:** all existing matches go to review, or sort by newest.
- **Criteria matching** in the sync job (all keywords, excluded words, price, `match_score`): not built, see `feature/SeachCriteria.Feature.md` section 12.
- **Saved Searches:** how OLX takes price and location in the query (spike); multiple users (`userId` is kept in the model). Edit and pause (`PUT /searches/{id}`) come later.
- **Listing fields** _(proposal)_: `match_score`, `expired`, `last_seen`, `price_at_decision`, a `filtered` status (`domain.md`).

## Next steps

1. Run the spike from Lambda.
2. Confirm the data model and sync flow against the spike results.
3. `dev` has its state bucket, OIDC provider and `github-actions-dev` role; set up the GitHub environments and deploy it through CI. For `prod`, create the same by hand (`terraform-state-s3-vt-prod`, `github-actions-prod`), see `infra/README.md`.
