# Contributing to ASA Golf

## Rules of the project

- **Scope:** UC Davis women's golf only; only courses the team played; the official roster decides identity.
- **No invented data:** no fabricated or inferred data. Discrepancies are recorded, never corrected silently.
- **Competitors** appear only at team level. Held identities stay held.
- **No scraping** around access restrictions: Clippd collection is paused until Clippd gives written permission (`docs/clippd-access.md`).
- **Approval first:** decisions that change data interpretation, access policy, hosting or costs go to the project manager first (`docs/sprint-6-audit.md`, "Decisions for the project manager").

## Workflow

1. **Branch** from `main`: `feat/…`, `fix/…`, `docs/…`. One topic per branch. A branch that builds on another open branch still targets `main`; its pull request shows the other branch's commits until that one merges, and says so in its description. (A pull request whose base branch is deleted is closed by GitHub, not retargeted: that is how PR #7 ended up "closed" although its content is on `main`.) Never delete a branch that is the base of an open pull request.
2. **Commits** follow Conventional Commits: `feat(api): …`, `fix(loads): …`, `docs: …`, `test: …`, `ci: …`, `perf: …`. The subject says what changes; the body says why.
   - **Authorship:** commits carry only the author's name (AnikMajumdar). Do not add `Co-authored-by` or tool trailers.
3. **Before pushing:**

   ```
   uv run ruff check . && uv run mypy && bash scripts/check_secrets.sh && uv run pytest -q
   cd frontend && npm run lint && npm run typecheck && npm test
   ```

   If you changed routes or response models: `uv run python scripts/export_openapi.py && (cd frontend && npm run gen:api)`, and update `docs/api/api-contract.md`.
4. **Push.** CI runs on every push and every pull request.
5. **Open a pull request** that explains what changes, why, how it was tested, and what needs the project manager. "All required checks" must pass.
6. **Merge** only after the project manager authorizes it: with a merge commit (no squash, no rebase), in stack order. **Never force-push or rewrite shared history.**

## Required checks and branch protection

CI (`.github/workflows/ci.yml`) has four jobs and one aggregate:

| Check | What it enforces |
|---|---|
| Backend lint and types | ruff, mypy, the project's secret patterns |
| Secret and dependency scans | gitleaks over the full history, pip-audit, npm audit (high and critical) |
| Backend tests on PostgreSQL 18.7 | Migrations (single head, offline SQL, up, check, down, up); all tests; coverage gates |
| Dashboard and full-stack end-to-end tests on PostgreSQL 18.7 | API contract unchanged, ESLint, TypeScript, unit coverage, production build, Playwright through the read-only role |
| **All required checks** | Fails unless every job above succeeded |

**To do (repository administrator):** GitHub → Settings → Branches → add a rule (or ruleset) for `main`:
- Require a pull request before merging.
- Require status checks to pass: **All required checks**; require branches to be up to date.
- Block force pushes and deletions.
- Do not allow bypassing the above settings.

Protected branches are available for public repositories on GitHub Free. `main` has no protection today.

## Code standards

- **Python:** 3.12, type annotations everywhere (mypy runs on `src`), ruff clean.
  - Small functions with one job; explicit errors; no hidden side effects.
  - Analytics stay pure (no database or web imports; a test checks this).
  - Every database read for analytics goes through `asa_golf/queries.py`.
- **API:**
  - Every route needs an access rule in `asa_golf/api/authorization.py`, and the matrix in `docs/security.md` must match (a test checks both).
  - Errors use `ApiError` and the one error format; never return exception text.
  - New configuration goes through `asa_golf/api/settings.py`, failing closed on invalid values.
- **Dashboard:** Server Components call the API through `frontend/src/lib/api`; the browser never calls the API. Follow `docs/design-system.md`.
- **Secrets:** never in code, tests, logs or documentation. Test values must not look like real credentials.
- **Comments:** only where the code needs explaining.
- **Documentation:** update the affected document in the same pull request (`docs/index.md` lists them).
