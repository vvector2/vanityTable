---
paths:
  - "docs/**/*.md"
---

# Docs

- Plain, short English. Prefer tables and lists over long prose.
- Keep the `Date | Status` line at the top up to date.
- Mark anything not yet agreed with _(proposal)_ and move resolved questions out of "Open items".
- When a decision changes, update `architecture.md` and the topic file it affects (`domain.md`, `awsArchitecture.md`, `schema.md`) so they do not contradict each other. `feature/` holds accepted specs; change them only to record acceptance.
- After an API change, regenerate `docs/listingApiSwagger.json` from the FastAPI app (`app.openapi()`).
