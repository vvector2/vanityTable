# ListingPublisher

Writes the listings OlxScraper found (`docs/feature/SyncScaling.Feature.md`). A Lambda triggered by the publisher queue: one `PublishListing` is one `POST /listings` to the Listings API.

- `201` created and `409` already known are both done; a known listing is never changed, so a scan never overwrites a decision.
- Any other failure goes back to the queue (partial batch response) and, after 3 receives, to the dead-letter queue.

```
src/
  handler.py      Lambda entry point (handler.lambda_handler)
  publisher.py    one message: create the listing
tests/            pytest, with a fake Listings API
```

```
pipenv install --dev
pipenv run pytest -q
docker build --platform linux/amd64 --provenance=false -f listingPublisher/Dockerfile -t toaletka-listing-publisher .   # from the repository root
```

Env: `LISTING_API_URL` and `COGNITO_*` (`syncCommon/sync_common/settings.py`).
