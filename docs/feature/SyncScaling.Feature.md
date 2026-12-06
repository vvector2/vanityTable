# Feature: Sync scaling (queue-based scan saga)

Date: 2026-12-06 | Status: accepted and built (code, local run, e2e, Terraform). Not yet deployed to `dev`.

## 1. Goal

One sync Lambda used to do the whole scan: load the search, fetch OLX page by page about 15 s apart, upload every listing, report the job. A search with 30 pages took about 15 minutes and hit the Lambda limit, so active searches were capped at 3.

The scan is now split into three Lambdas connected by SQS:

- **JobOrchestrator** is the saga orchestrator. It owns the scan "recipe" (today: OLX entry analysis, then pages, then publishing) and the job's state.
- **OlxScraper** first runs an **entry analysis** (page 1 gives the number of pages), then scrapes the other pages **in parallel, up to 4 at once**.
- **ListingPublisher** writes each found listing through the Listings API.

This replaces two MVP rules on purpose (`mpv.md` sections 2 and 7): there is no 30-minute schedule, and OLX is no longer fetched as one request stream about 15 s apart. `mpv.md` stays as the record of the MVP.

## 2. Flow

![Scan pipeline](syncScaling.svg)

1. The UI calls `POST /scan-job`. The API creates the job and puts `ScanRequested` on the **orchestrator queue**.
2. JobOrchestrator loads the search, marks the job `running` (step `analyzing`) and sends `AnalyzeEntry` to the **scraper queue**.
3. OlxScraper loads page 1, reads `totalPages`, sends page 1's matches to the **publisher queue** and reports `EntryAnalyzed` to the orchestrator queue.
4. JobOrchestrator records `totalPages` (step `scraping`) and page 1, then sends one `ScrapePage` for each of pages 2 to N.
5. Up to 4 OlxScraper instances scrape pages in parallel. Each sends its matches to the publisher queue and reports `PageScraped` or `PageFailed`.
6. ListingPublisher calls `POST /listings` for each listing.
7. When every page is reported, JobOrchestrator closes the job: `succeeded`, or `failed` (step `done`).

The orchestrator, not the scraper, sends the page messages. It records `totalPages` first, so a page report can never arrive before the job knows how many pages to expect.

## 3. Messages

JSON bodies with a `type`, plus `jobId` and `searchId` on every message. Defined once in `syncCommon/sync_common/messages.py`.

| Message          | Queue        | Sent by      | Payload                                   |
| ---------------- | ------------ | ------------ | ----------------------------------------- |
| `ScanRequested`  | orchestrator | Listings API | `maxPages` (optional, local runs)         |
| `AnalyzeEntry`   | scraper      | orchestrator | `source`, `criteria`, `maxPages`          |
| `EntryAnalyzed`  | orchestrator | scraper      | `totalPages`, page 1's `found`, `matched` |
| `ScrapePage`     | scraper      | orchestrator | `source`, `criteria`, `page`              |
| `PageScraped`    | orchestrator | scraper      | `page`, `found`, `matched`                |
| `PageFailed`     | orchestrator | scraper      | `page`, `error`, `blocked`                |
| `PublishListing` | publisher    | scraper      | `source`, one source listing              |

## 4. Saga rules

- **State** lives in `ScanJobs` and is written only through the Listings API: `step` (`analyzing`, `scraping`, `done`), `totalPages`, `pagesDone` and `pagesFailed` (number sets), `matchedCount`.
- **Idempotent.** SQS may deliver a message twice. A page is added to a set (`POST /scan-job/{id}/pages`), so it counts once. `totalPages` and the page fan-out happen only on the first `EntryAnalyzed`.
- **Completion.** When `pagesDone + pagesFailed` covers `totalPages`, the orchestrator closes the job: all done is `succeeded`; otherwise `failed` with "N of M pages failed". Listings from good pages stay. Closing is conditional (`created` or `running` only), so a second close gets `409 SCAN_JOB_FINISHED` and is ignored.
- **Block (HTTP 429 or captcha) is the compensation step.** The orchestrator fails the whole job. Scrapers read the job before fetching (`GET /scan-job/{id}`) and drop pages of a finished job, so no more requests go to OLX.
- **A failed entry analysis** fails the job ("Entry analysis failed").
- **The job does not wait for the publisher.** It is done when all pages are reported. A failed publish is retried through SQS and ends in the publisher's dead-letter queue.
- **Decisions are never touched.** `POST /listings` answers `409` for a known listing, and the publisher treats that as done.
- **One active scan per search** (was: one across all searches). OLX load is capped by the scraper's concurrency across all scans, so the old limit of 3 active searches is gone.
- **Timeout.** A job still `created` or `running` after 15 minutes counts as `failed`, as before.
- **Recipes.** `jobOrchestrator/src/saga/recipes.py` maps a search's source to its steps. Only `olx` exists; another source is a new adapter, scraper and recipe.

## 5. Fetch rules (replace `mpv.md` section 7)

- Up to 4 results pages load at once across all scans (Terraform `scraper_concurrency`, the scraper's event source mapping `maximum_concurrency`).
- No fixed delay between pages; a random 0 to 5 s wait before each page load (`page_jitter_seconds`), so parallel loads are not in step.
- HTTP 403, 5xx, a timeout or a network error reloads the same page after a random 30 to 60 s, up to 3 attempts; then the page is `failed`.
- HTTP 429 or a captcha stops the whole job at once (`blocked`). Protections are never circumvented.
- A scan reads at most `max_pages` pages (Terraform, default all).
- The OLX query is still the search's first keyword; the other criteria are not applied yet (`SeachCriteria.Feature.md` section 12).

The block risk at 4 parallel loads is accepted. If OLX blocks, lower `scraper_concurrency` (at least 2, the AWS minimum).

## 6. AWS

| Lambda           | Memory  | Timeout | Queue (visibility) | Batch | Concurrency |
| ---------------- | ------- | ------- | ------------------ | ----- | ----------- |
| JobOrchestrator  | 256 MB  | 60 s    | orchestrator (6 min) | 10  | –           |
| OlxScraper       | 2048 MB | 360 s   | scraper (36 min)   | 1     | 4           |
| ListingPublisher | 256 MB  | 60 s    | publisher (6 min)  | 10    | –           |

- Standard SQS queues, each with a dead-letter queue after 3 receives. Event source mappings report partial batch failures.
- Each Lambda has its own role: receive on its own queue, send only to the queues it writes to, read its client secret.
- The three share the Cognito M2M client (`listings/create`, `listings/read`, `searches/read`).
- The API sends `ScanRequested` with `sqs:SendMessage` (env `SCAN_QUEUE_URL`) instead of invoking a Lambda.
- The EventBridge schedule is removed. It can come back as one more message into the orchestrator queue.

## 7. Projects

| Folder               | Content                                                                 |
| -------------------- | ----------------------------------------------------------------------- |
| `syncCommon/`        | Package `sync_common`: messages, SQS helpers, Listings API client, local SQS worker |
| `jobOrchestrator/`   | JobOrchestrator Lambda (`saga/`: orchestrator, recipes)                 |
| `olxScraper/`        | OlxScraper Lambda and the OLX adapter (was `syncJob/`)                  |
| `listingPublisher/`  | ListingPublisher Lambda                                                 |

Locally and in the e2e test, LocalStack provides the queues and `sync_common.local_sqs_worker` plays the event source mapping (the scraper with 4 threads).
