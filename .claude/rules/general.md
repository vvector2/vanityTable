# General rules

- `docs/feature/mpv.md`, `docs/architecture.md` and the topic files it lists (`domain.md`, `awsArchitecture.md`, `schema.md`, `listingApiSwagger.json`) are the source of truth. If a change contradicts them, stop and say so instead of silently diverging.
- Sections marked _(proposal)_ in the docs are not agreed. Do not build on them as final without confirming with the user.
- Keep the MVP small. Notifications, accounts and other marketplaces are out of scope. Searches (`feature/SeachCriteria.Feature.md`, `feature/AiSearch.Feature.md`) bring multiple products and a required `priceMax`; applying price and the other criteria in the sync job is still out of scope.
- Low running cost matters: prefer pay-per-request and serverless options, and avoid always-on resources (e.g. NAT Gateway) unless the user agrees.
- Never store seller personal data. Store photo links, not copies.
- Code, comments, commit messages and docs are written in English. User-facing UI text is in Polish.
- Branches: the only long-lived branch is `master`; there is no `develop` branch. When the user says "develop", they mean `master`.
