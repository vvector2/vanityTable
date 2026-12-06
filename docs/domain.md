# Toaletka: Domain

Date: 2026-12-06 | Status: describes the model; scan job progress fields from `feature/SyncScaling.Feature.md`. Sections marked _(proposal)_ are not yet agreed.

The main entities, what they mean, and their key properties. Storage details are in `schema.md`, the API in `listingApiSwagger.json`, and how the parts run on AWS in `awsArchitecture.md`.

## Entities at a glance

```
User 1 --- * Search 1 --- * Listing
                |
                +--- * Scan job (one scan of one search)
```

| Entity       | Meaning                                                                           |
| ------------ | --------------------------------------------------------------------------------- |
| User         | The one person who reviews listings. A Cognito user, created by hand; no sign-up. |
| Search       | What the user is looking for: a title, criteria and a reference image. Owns its own listings. |
| Criteria     | The filter inside a search: keywords, excluded words, price range, location.      |
| Listing      | One OLX ad as seen by one search, with the user's decision on it.                 |
| Scan job     | One scan of one search: the state of the scan saga that fetches OLX and uploads new listings. |
| Source listing | The adapter's normalized view of an ad, before it becomes a listing.           |

## Search

| Property    | Meaning                                                              |
| ----------- | -------------------------------------------------------------------- |
| `id`        | UUID                                                                 |
| `userId`    | Owner, the Cognito `sub`. One user for now; kept for later.          |
| `title`     | Shown on the home screen, 1 to 80 characters                         |
| `criteria`  | See Criteria                                                         |
| `status`    | Always `active` for now; pausing comes later                         |
| image       | One reference image (JPEG in S3, at most 1600 px, no EXIF). Required for new searches; older ones have none. Shown only; not used for matching |
| `createdAt`, `updatedAt` | ISO-8601 UTC                                            |

Rules:

- A new search needs at least one keyword, `priceMax` and an image (`feature/AiSearch.Feature.md`).
- Searches are created and deleted, never edited. To change the criteria, delete the search and create a new one.
- Deleting a search deletes its listings and its image.

### AI search (how a search is made)

The user describes the search in Polish; Claude Haiku 5.5 turns the text into criteria (`POST /chat/search`). The API keeps no conversation: each call carries all messages so far (up to 5, 500 characters each).

- The answer is `Complete` when `keywords` and `priceMax` are set, otherwise `Incomplete` with one question asking for everything missing. The code decides, not the model.
- Each user may use 50,000 model tokens per UTC day (counted in the `Usage` table); over that, `429` and the model is not called.
- Only the user's text is sent to the model; the image never is.

## Criteria

| Property          | Meaning                                                                       |
| ----------------- | ----------------------------------------------------------------------------- |
| `keywords`        | 1 to 10 words, each 2 to 50 characters. Fuzzy-matched.                        |
| `excludeKeywords` | Up to 10 words. A listing containing one is dropped.                          |
| `priceMin`, `priceMax` | Whole PLN, 0 or more; `priceMin <= priceMax`. `priceMax` is required for new searches, optional on older ones |
| `location`        | Optional `{ city, radiusKm }`                                                 |
| `description`     | Free text up to 500 characters. Shown only; not used for matching.            |

The scan uses only the first keyword in the OLX query and does not yet apply the other criteria (`feature/SeachCriteria.Feature.md`, section 12).

## Listing

One item per search and OLX ad pair. The same ad in two searches is two listings with independent decisions.

| Property      | Meaning                                                                    |
| ------------- | -------------------------------------------------------------------------- |
| `id`          | UUIDv5 of `searchId:sourceId`, so the same pair always maps to one listing |
| `searchId`    | The search it belongs to. Missing on listings from before searches.        |
| `sourceId`    | Source name plus the ad's id there, e.g. `olx:123`                         |
| `title`, `description`, `url` | From the ad. `description` may be missing.                 |
| `price`, `currency` | Whole number or null; currency defaults to `PLN`                     |
| `location`    | City text from the ad, or null                                             |
| `images`      | Photo links. Photos are never copied.                                      |
| `status`      | The decision, see Lifecycle                                                |
| `firstSeenAt`, `updatedAt` | ISO-8601 UTC. Lists are sorted by `firstSeenAt`, newest first. |

No seller personal data is stored.

### Lifecycle

```
new --accept--> saved
 |                ^ |
 +--reject--> rejected   (every change can be undone, back to any status)
```

| Status     | UI tab         | Meaning                                   |
| ---------- | -------------- | ----------------------------------------- |
| `new`      | To review      | Uploaded by a scan, not decided yet       |
| `saved`    | Accepted       | The user wants it                         |
| `rejected` | Rejected       | Not wanted. It does not come back, even if the ad is edited. |

- A listing is known by its `id`. Uploading a known listing again changes nothing (the API answers `409`), so a scan never overwrites a decision.
- A deleted listing is no longer known; the next scan adds it again as `new` if the ad is still on OLX.

Planned _(proposal)_: `match_score` (best fuzzy similarity), `expired` and `last_seen` (the ad left OLX), `price_at_decision`, and a `filtered` status for ads seen but not matching.

## Scan job

One scan of one search, and the state of its saga (`feature/SyncScaling.Feature.md`). Scans start from the UI only; there is no schedule.

| Property     | Meaning                                                          |
| ------------ | ---------------------------------------------------------------- |
| `id`         | UUID                                                             |
| `searchId`   | The search scanned; missing on old jobs                          |
| `status`     | `created` → `running` → `succeeded` or `failed`                  |
| `step`       | `analyzing` (page 1, to learn the page count) → `scraping` → `done` |
| `totalPages` | Pages to scrape, known after the entry analysis                  |
| `pagesDone`, `pagesFailed` | Pages reported so far (the API returns counts)     |
| `matchedCount` | Listings found on the reported pages that passed the criteria  |
| `createdAt`, `finishedAt` | ISO-8601 UTC                                        |
| `error`      | Why it failed, up to 1000 characters                             |

Rules:

- One active scan per search. Starting a scan of a search that has one `created` or `running` returns the active one. Scans of different searches run at the same time; OLX load is capped by the scraper's concurrency.
- A page is recorded once, however often it is reported. When every page is in, the job is `succeeded` if all pages were scraped, otherwise `failed` ("N of M pages failed"). An HTTP 429 or captcha fails the job at once.
- A finished job cannot change: a later status update is refused (`409`).
- A job still `created` or `running` after 15 minutes counts as `failed` (the saga stalled).
- Jobs are kept for 3 days.
- **Last successful sync** (shown in the UI) is the finish time of the newest `succeeded` job.

## Source listing (adapter contract)

The source adapter is the only code that knows OLX. It returns: `olx_id`, `title`, `description` (may be missing until the ad page is fetched), `price` (number or null), `url`, `photo_urls[]`, `is_active`, plus a few non-personal extras. The rest of the app depends only on this shape, so the source can be replaced.

## Matching rules

Target design, from `feature/mpv.md` section 3. Not built yet.

- Split title and description into words; normalize case and Polish diacritics.
- Compare each word with each search keyword; the best similarity is the listing's `match_score`.
- A listing passes if the score is at or above the threshold and the word is not on the exceptions list. Threshold and exceptions are global settings in SSM, tuned on real results. Starting bias: let more through.
- A listing with an `excludeKeywords` word, or a price outside the range, is dropped.
- The listing must be active and have at least one photo.
