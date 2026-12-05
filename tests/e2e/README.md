# End-to-end test

One browser test that runs the real user flow against the whole app on your machine:

1. sign in (dev Cognito hosted page)
2. type a search and click **Szukaj**
3. open it and click **Skanuj teraz**
4. accept one listing, reject another
5. go back to **Moje wyszukiwania**
6. reload, open the same search again and check the decisions are still there

Each step checks the UI and, where data changes, the DynamoDB tables in LocalStack.

## How it runs

| Piece        | Where                                                                 |
| ------------ | --------------------------------------------------------------------- |
| LocalStack   | Docker Compose (`docker-compose.yml`), tables from `scripts/local/localstack-init` |
| Listings API | Docker Compose, built from `listingApi/Dockerfile`                    |
| Sync job     | Docker Compose, built from `syncJob/Dockerfile`, behind `local/local_lambda.py` |
| Fake OLX     | Docker Compose, `fake_olx/server.py` serving `fake_olx/fixtures/ads.json` (live OLX is never called) |
| UI           | Docker Compose, Vite dev server (`ui.Dockerfile`) on http://localhost:5173 |
| Cognito      | the real `dev` pool (sign-in and tokens)                              |
| Test         | pytest + Playwright (Python) on your machine                          |

## Run it

1. Signed in to the dev AWS account (as for `launch.cmd`).
2. `launch.cmd` stopped (same ports: 4566, 5173, 8000).
3. Copy `.env.example` to `.env` and fill in your dev user.
4. From the repo root:

```powershell
.\e2e.cmd
```

Options: `.\e2e.cmd --headed` to watch, `--headed --slowmo 500` to watch slowly, `-KeepRunning`
to leave the containers up after the run.

On failure the script prints the container logs, and `test-results/` holds a screenshot and a
Playwright trace (`pipenv run playwright show-trace test-results/<test>/trace.zip`).

## Changing the fixture

The fake OLX serves every ad in `fake_olx/fixtures/ads.json` on one results page, in the
`window.__PRERENDERED_STATE__` shape the bot reads. The test expects exactly those titles, so
adding an ad changes the expected counts in `test_review_flow.py`.
