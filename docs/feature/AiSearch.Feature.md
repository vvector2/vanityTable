# Feature: AI Search (criteria from free text)

Date: 2026-12-06 | Status: done; backend (Listings API, Terraform, local and e2e stacks with a fake model) and UI built, covered by the e2e test

## 1. Goal

On Home the user types what they want. The API turns the text into criteria and asks a question if something is missing. When the criteria are complete, the user adds a reference image and creates the search. It replaces the fixed criteria behind "Czego szukasz?".

## 2. Scope

| In                                     | Out                                                    |
| -------------------------------------- | ------------------------------------------------------ |
| Criteria extracted from text by AI     | Matching by image similarity; the model does not see the image |
| Follow-up questions in Polish          | Applying price and other criteria in the sync job      |
| One image: upload, validation, S3      | Several images, editing a search                       |
| Token limit per user                   | Stored chat history                                    |

## 3. Required to create a search

| Field      | Rule                                  | Collected by         |
| ---------- | ------------------------------------- | -------------------- |
| `keywords` | At least one                          | `POST /chat/search`  |
| `priceMax` | Required. `priceMin` stays optional   | `POST /chat/search`  |
| image      | One file                              | `POST /searches`     |

Other fields (`excludeKeywords`, `location`, `description`) are optional. Existing limits stay.

## 4. API

Flow:

1. The user types; the UI sends `POST /chat/search`.
2. If the answer is `Incomplete`, the user replies and the UI sends it again.
3. On `Complete` the user sees the criteria, drops in an image and confirms; the UI sends `POST /searches`.

| Method | Path           | Body                                        | Scope            |
| ------ | -------------- | ------------------------------------------- | ---------------- |
| POST   | `/chat/search` | JSON, text only                             | `searches/write` |
| POST   | `/searches`    | Changed: `multipart/form-data` with image   | `searches/write` |

Request of `/chat/search` (the API keeps no conversation state):

```json
{ "messages": ["szukam retro toaletki", "do 600 zł"] }
```

Response:

```json
{ "status": "Incomplete", "title": "Retro toaletka", "criteria": { "keywords": ["toaletka"], "priceMax": null }, "question": "Do jakiej kwoty szukasz?" }
```

- `status` is `Complete` or `Incomplete`, based on `keywords` and `priceMax`. Code decides it, not the model.
- `Complete` has no `question`.
- The question asks for everything missing at once.
- The model answers with a JSON schema; the API validates the result.

`POST /searches` parts:

| Part     | Notes                                      |
| -------- | ------------------------------------------ |
| `search` | JSON: `title` and `criteria`, as today     |
| `image`  | The file, required                         |

## 5. Image

| Rule        | Value                                                     |
| ----------- | --------------------------------------------------------- |
| Formats     | JPEG, PNG, WebP, checked from the file content, not the name |
| File size   | Up to 5 MB                                                |
| Dimensions  | Up to 6000 x 6000 px                                      |
| Processing  | Resize to at most 1600 px, re-encode as JPEG, drop EXIF (GPS) |

- The file arrives with `POST /searches` and is validated before anything is stored. An invalid file means no search is created.
- New private bucket, separate from the UI bucket.
- Key: `searches/<userId>/<searchId>.jpg`.
- If saving the search fails, the API deletes the uploaded image.
- Deleting a search deletes its image.
- The UI shows the image through a short-lived presigned URL.
- Errors: `400 VALIDATION_ERROR` (missing image, format, dimensions), `413` (too big).

## 6. Model

- Claude Haiku 5.5 through Anthropic's API (not Bedrock). Model id is configuration.
- Paid with prepaid credits, auto-reload off, so the model cost cannot exceed what was bought.
- The API key is created by hand and stored in SSM Parameter Store (SecureString), one per environment. Never in git.
- Only the user's text is sent to Anthropic.
- Check first: about 20 real Polish prompts, including JSON schema output.

## 7. Limits

| Limit                       | Value  |
| --------------------------- | ------ |
| Tokens per user per day (UTC) | 50,000 |
| Characters per message      | 500    |
| Messages per chat             | 5      |
| Output tokens per call      | 400    |

- New table `Usage`: key `<userId>#<date>`, token counter, TTL.
- Tokens are reserved with a conditional update before the call and corrected afterwards.
- Over a limit: `429`. Model failure: `502`. No credits left: `503`, and the UI says AI search is unavailable.
- Prepaid credits are the backstop for model cost. The rest of AWS is billed as before.

## 8. Changes needed

| Part      | Change                                                                 |
| --------- | ---------------------------------------------------------------------- |
| API       | New `/chat/search`; `/searches` takes multipart; `Pillow`, `python-multipart`, `anthropic`; settings for model, key parameter and bucket |
| Terraform | Image bucket, `Usage` table, IAM (`ssm:GetParameter` on the key, S3 object actions), env vars |
| UI        | Question and answer, then criteria with drag and drop (file picker on phones) and confirm; remove fixed criteria |
| Local, CI | S3 and `Usage` table in LocalStack; fake model for local runs and e2e   |
| Docs      | `domain.md`, `schema.md`, `awsArchitecture.md`, `architecture.md`, swagger |

- Existing searches have no image or may have no `priceMax`: both stay optional when reading.
- `.claude/rules/general.md` says price filters and multiple products are out of scope. Update it with this feature.

## 9. Acceptance criteria

1. Text without a price gives `Incomplete` with a question; answering it gives `Complete` without one.
2. `POST /searches` without an image is rejected.
3. A wrong format or a file over 5 MB is rejected; no image and no search are stored.
4. A user over the daily limit gets `429` and the model is not called.
5. A search cannot be created without a keyword, `priceMax` and an image.
