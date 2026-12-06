---
paths:
  - "syncCommon/**/*.py"
  - "jobOrchestrator/**/*.py"
  - "olxScraper/**/*.py"
  - "listingPublisher/**/*.py"
---

# Python backend (Lambda)

- Keep handlers thin: parse the SQS event (`sync_common.queues.handle_sqs_event`), call a plain class built with its dependencies, return the partial batch response. Business logic must be testable without AWS.
- Shared code (messages, SQS, Listings API client) lives in `syncCommon/`; a message shape changes there only, for producer and consumer at once.
- Handlers are idempotent: SQS delivers at least once. Saga state goes through the Listings API, never Lambda memory.
- Read the fuzzy threshold, exceptions list and search settings from SSM at runtime. Never hard-code them.
- Sync must be safe on failure:
  - a known listing's `status` and decision are never overwritten by sync
  - listings are marked `expired` only after a fully successful fetch
  - `META#sync.last_success_at` is written last, only when everything succeeded
- Matching: split title and description into words, normalize case and Polish diacritics, score each word against "toaletka" with `rapidfuzz`, store the best score as `match_score`, and skip words on the exceptions list.
- Use `boto3` from the Lambda runtime; do not bundle it.
- Use type hints. Use `pytest` for tests and `moto` or stubs for AWS.
