# End-to-end test

One browser test that runs the real user flow against the whole app, on your machine or in
GitHub Actions:

1. sign in (dev Cognito hosted page)
2. describe a search to AI search (`POST /chat/search`), answer its price question, and create
   the search with an image (multipart `POST /searches`); for now through the API with the
   signed-in UI's token, as the UI has no AI search screens yet
3. open it and click **Skanuj teraz**
4. accept one listing, reject another
5. go back to **Moje wyszukiwania**
6. reload, open the same search again and check the decisions are still there

Each step checks the UI and, where data changes, the DynamoDB tables and the S3 bucket in LocalStack.
AI search uses the API's fake model (`AI_PROVIDER=fake`): hard-coded answers, the keyword
`toaletka` and the last amount in the messages as `priceMax`. Anthropic is never called.

## How it runs

| Piece        | Where                                                                 |
| ------------ | --------------------------------------------------------------------- |
| LocalStack   | Docker Compose (`docker-compose.yml`), DynamoDB tables and the image bucket from `scripts/local/localstack-init` |
| Listings API | Docker Compose, built from `listingApi/Dockerfile`                    |
| Sync job     | Docker Compose, built from `syncJob/Dockerfile`, behind `local/local_lambda.py` |
| Fake OLX     | Docker Compose, `fake_olx/server.py` serving `fake_olx/fixtures/ads.json` (live OLX is never called) |
| UI           | Docker Compose, Vite dev server (`ui.Dockerfile`) on http://localhost:5173 |
| Cognito      | the real `dev` pool (sign-in and tokens); public settings in `dev-cognito.env` |
| Test         | pytest + Playwright (Python) on your machine or the CI runner         |

No AWS credentials are needed. The test needs three secrets: a dev pool user (`E2E_USERNAME`,
`E2E_PASSWORD`) and the dev sync client's secret (`SYNC_CLIENT_SECRET`), which the sync job uses
for its client-credentials token. If Terraform recreates the pool, its domain or an app client,
refresh `dev-cognito.env` from `terraform output` (dev) and the secret from SSM.

## Run it on your machine

1. `launch.cmd` stopped (same ports: 4566, 5173, 8000).
2. Copy `.env.example` to `.env` and fill in the three values (environment variables win over it).
3. From the repo root:

```powershell
.\scripts\win\e2e.cmd
```

Options: `.\scripts\win\e2e.cmd --headed` to watch, `--headed --slowmo 500` to watch slowly, `-KeepRunning`
to leave the containers up after the run.

On failure the script prints the container logs, and `test-results/` holds a screenshot and a
Playwright trace (`pipenv run playwright show-trace test-results/<test>/trace.zip`).

## Run it in GitHub Actions

The `e2e` job in `.github/workflows/ci.yml` runs `scripts/ci/e2e.sh` on every pull request to
`master` and on every push to `master`, where a failure stops the `dev` deploy (`deploy-dev.yml`
calls `ci.yml`). It runs on `ubuntu-24.04` (`ubuntu-slim` has no Docker daemon). On failure the job prints the
container logs and uploads `test-results/` as the `e2e-test-results` artifact.

It signs in with a dedicated CI user in the dev pool (a test user only; the product still has
one user). One-time setup, from `cmd` signed in to the dev account:

1. Find the pool ID:

   ```
   aws cognito-idp list-user-pools --max-results 20 --region eu-central-1 --query "UserPools[?Name=='toaletka'].Id" --output text
   ```

2. Create the user without an invitation email and give it a permanent password (12+ characters
   with upper case, lower case and a digit):

   ```
   aws cognito-idp admin-create-user --region eu-central-1 --user-pool-id <POOL_ID> --username e2e-ci@example.com --user-attributes Name=email,Value=e2e-ci@example.com Name=email_verified,Value=true --message-action SUPPRESS
   aws cognito-idp admin-set-user-password --region eu-central-1 --user-pool-id <POOL_ID> --username e2e-ci@example.com --password <PASSWORD> --permanent
   ```

3. Read the sync client secret:

   ```
   aws ssm get-parameter --region eu-central-1 --name /toaletka/sync/cognito-client-secret --with-decryption --query Parameter.Value --output text
   ```

4. Add the repository secrets (each command prompts for the value):

   ```
   gh secret set E2E_USERNAME
   gh secret set E2E_PASSWORD
   gh secret set SYNC_CLIENT_SECRET
   ```

## Changing the fixture

The fake OLX serves every ad in `fake_olx/fixtures/ads.json` on one results page, in the
`window.__PRERENDERED_STATE__` shape the bot reads. The test expects exactly those titles, so
adding an ad changes the expected counts in `test_review_flow.py`.
