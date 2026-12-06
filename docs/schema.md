# Toaletka: Database schema

Date: 2026-12-06 | Status: matches `infra/modules/common/dynamodb.tf`; ScanJobs progress attributes added (`feature/SyncScaling.Feature.md`).

DynamoDB, region `eu-central-1`. Every table is on-demand (pay per request) and has a string partition key `id`. Table names get the environment prefix (`<name>-listings`, `<name>-searches`, `<name>-scan-jobs`, `<name>-usage`). What the entities mean: `domain.md`.

## Tables

| Table       | Holds                          | Deletion protection | Point-in-time recovery | TTL         |
| ----------- | ------------------------------ | ------------------- | ---------------------- | ----------- |
| `Listings`  | Listings and their decisions   | yes                 | yes                    | no          |
| `Searches`  | Searches and their criteria    | yes                 | yes                    | no          |
| `ScanJobs`  | One item per scan              | no                  | no                     | `expiresAt` |
| `Usage`     | AI search tokens per user per day | no               | no                     | `expiresAt` |

Decisions and criteria cannot be rebuilt, so their tables are protected. Scan jobs are short-lived status data.

## Listings

| Attribute      | Type | Notes                                                       |
| -------------- | ---- | ----------------------------------------------------------- |
| `id`           | S    | Partition key. UUIDv5 of `searchId:sourceId`                |
| `searchId`     | S    | Missing on listings from before searches                    |
| `sourceId`     | S    | e.g. `olx:123`                                              |
| `searchStatus` | S    | `<searchId>#<status>`, rewritten on every status change     |
| `status`       | S    | `new`, `saved`, `rejected`                                  |
| `title`        | S    |                                                             |
| `description`  | S    | Optional                                                    |
| `price`        | N    | Optional, whole number                                      |
| `currency`     | S    | Default `PLN`                                               |
| `location`     | S    | Optional                                                    |
| `url`          | S    |                                                             |
| `images`       | L    | Photo URLs                                                  |
| `firstSeenAt`  | S    | ISO-8601 UTC                                                |
| `updatedAt`    | S    | ISO-8601 UTC                                                |

| GSI                              | Partition key  | Sort key      | Projection |
| -------------------------------- | -------------- | ------------- | ---------- |
| `searchStatus-firstSeenAt-index` | `searchStatus` | `firstSeenAt` | ALL        |
| `sourceId-index`                 | `sourceId`     | –             | ALL        |

A GSI key is one attribute, so the search and status pair is stored explicitly in `searchStatus`. Listings without `searchStatus` (older than searches) are in no GSI and appear in no view.

## Searches

| Attribute   | Type | Notes                                                  |
| ----------- | ---- | ------------------------------------------------------ |
| `id`        | S    | Partition key. UUID                                    |
| `userId`    | S    | Cognito `sub`                                          |
| `title`     | S    |                                                        |
| `criteria`  | M    | `keywords`, `excludeKeywords`, `priceMin`, `priceMax`, `location` (`city`, `radiusKm`), `description`; unset fields left out |
| `status`    | S    | `active`                                               |
| `imageKey`  | S    | S3 key of the reference image, `searches/<userId>/<searchId>.jpg`; missing on searches from before AI search |
| `createdAt` | S    | ISO-8601 UTC                                           |
| `updatedAt` | S    | ISO-8601 UTC                                           |

`criteria.priceMax` is required for new searches (AI search) but may be missing on older ones.

| GSI                      | Partition key | Sort key    | Projection |
| ------------------------ | ------------- | ----------- | ---------- |
| `userId-createdAt-index` | `userId`      | `createdAt` | ALL        |
| `status-createdAt-index` | `status`      | `createdAt` | ALL        |

## ScanJobs

| Attribute    | Type | Notes                                               |
| ------------ | ---- | --------------------------------------------------- |
| `id`         | S    | Partition key. UUID                                 |
| `kind`       | S    | Always `scan`, so one GSI query lists every job     |
| `searchId`   | S    | Optional                                            |
| `status`     | S    | `created`, `running`, `succeeded`, `failed`         |
| `createdAt`  | S    | ISO-8601 UTC                                        |
| `finishedAt` | S    | Optional                                            |
| `error`      | S    | Optional, up to 1000 characters                     |
| `step`       | S    | Optional: `analyzing`, `scraping`, `done`           |
| `totalPages` | N    | Optional, set after the entry analysis              |
| `pagesDone`  | NS   | Optional, page numbers scraped                      |
| `pagesFailed`| NS   | Optional, page numbers that failed                  |
| `matchedCount` | N  | Optional, sum of matches over recorded pages        |
| `expiresAt`  | N    | TTL, epoch seconds, 3 days after creation           |

| GSI                    | Partition key | Sort key    | Projection |
| ---------------------- | ------------- | ----------- | ---------- |
| `kind-createdAt-index` | `kind`        | `createdAt` | ALL        |

## Usage

| Attribute   | Type | Notes                                                       |
| ----------- | ---- | ----------------------------------------------------------- |
| `id`        | S    | Partition key. `<userId>#<YYYY-MM-DD>` (UTC day)            |
| `tokens`    | N    | Model tokens counted that day, reservations included        |
| `expiresAt` | N    | TTL, epoch seconds, 2 days after the first call of the day  |

## Search images (S3)

Private bucket `<name>-search-images-*`, one JPEG per search at `searches/<userId>/<searchId>.jpg` (at most 1600 px, no EXIF). Written on `POST /searches`, deleted with the search.

## Access patterns

| Pattern                         | Implementation                                                                          |
| ------------------------------- | --------------------------------------------------------------------------------------- |
| One tab of a search, newest first | Query `searchStatus-firstSeenAt-index` by `searchStatus`, `ScanIndexForward=false`    |
| Page N                          | Query and skip `(N-1) * pageSize` items (fine at this scale)                            |
| Counts per search               | Three queries on `searchStatus-firstSeenAt-index` with `Select=COUNT`                   |
| Accept, reject, undo            | `GetItem` for `searchId`, then `UpdateItem` of `status`, `searchStatus`, `updatedAt`, conditioned on `searchId` |
| Upload from the scan pipeline   | `PutItem` with `attribute_not_exists(id)`, so a known listing is never overwritten      |
| Admin delete                    | `DeleteItem` with `attribute_exists(id)`                                                |
| Home screen                     | Query `userId-createdAt-index`, newest first                                            |
| Active searches                 | Query `status-createdAt-index` with `status = active` (`GET /searches?status=active`)  |
| Delete a search                 | Query its listings by the three `searchStatus` values, `BatchWriteItem` deletes, delete its image in S3, then delete the search |
| Reserve AI tokens               | `UpdateItem` `ADD tokens` on `<userId>#<day>` with `attribute_not_exists(tokens) OR tokens <= limit - reserved`; afterwards `ADD` the difference to the real count |
| Active scan, last success       | Query `kind-createdAt-index`, newest first, filtered by `status` (and `searchId` for the active scan of one search) |
| Scan progress                   | `UpdateItem` `SET` status, step, `totalPages`, conditioned on `status IN (created, running)`; a failed condition on an existing job is `409` |
| Record a page                   | `UpdateItem` `ADD pagesDone` (or `pagesFailed`) `:page`, `matchedCount :matched`, conditioned on the page not being in the set yet, so a repeated message counts once |

GSI reads are eventually consistent: after a status change the UI removes the listing locally instead of trusting an instant re-fetch.
