# Toaletka

Private app that watches OLX for retro/vintage vanity tables ("toaletka"), filters listings with fuzzy matching, and lets one user accept or reject them.

- Requirements: @docs/feature/mpv.md
- Architecture: @docs/architecture.md (index), @docs/domain.md, @docs/awsArchitecture.md; tables in `docs/schema.md`, API in `docs/listingApiSwagger.json`

Stack: Python scan pipeline on Lambda (three container images connected by SQS), Listings API on FastAPI in an always-on Lightsail container (accepted cost, see `docs/awsArchitecture.md`), DynamoDB, Cognito, SSM Parameter Store, React (S3 + CloudFront), Terraform. Region `eu-central-1`.

Repository layout:

- `jobOrchestrator/` JobOrchestrator Lambda, the scan saga's orchestrator (`docs/feature/SyncScaling.Feature.md`)
- `olxScraper/` OlxScraper Lambda and the OLX source adapter (one results page per message)
- `listingPublisher/` ListingPublisher Lambda, writes found listings through the Listings API
- `syncCommon/` package shared by the three: queue messages, SQS helpers, Listings API client, local SQS worker
- `listingApi/` Listings API (FastAPI), see `docs/listingApiSwagger.json`
- `ui/` React app
- `infra/` Terraform root module with child modules (`infra/README.md`)
- `scripts/` build and deploy scripts: `local/` for your machine (`local/deploy.sh --env dev|prod` is the full deploy, `launch.ps1`, `quick-sync.ps1`, `e2e.ps1`), `win/` Windows `.cmd` shortcuts for the local scripts (`.claude/rules/scripts.md`), `ci/` for GitHub Actions (deploy, `e2e.sh`), `lib/` shared deploy steps
- `tests/e2e/` end-to-end browser test (pytest + Playwright) against the app in Docker Compose with a fake OLX; run with `scripts\win\e2e.cmd` or in PR CI, no AWS credentials needed (`tests/e2e/README.md`)
- `.github/workflows/` CI on pull requests, deploys to `dev` and `prod` (`infra/README.md`)
- `docs/` architecture, domain, schema and API spec; `docs/feature/` accepted feature specs (MVP included)

Topic rules live in `.claude/rules/`; repeatable workflows live in `.claude/skills/`.
