# Sprint 6 Audit: Production Readiness

Prepared 2026-12-22. The audit began on 2026-12-21 by verifying the repository, GitHub and Neon directly (not the previous sprint's report). This document records what was found, what Sprint 6 did about it, and what remains for the project manager.

## State at the start (2026-12-21)

| Area | Found |
|---|---|
| `main` | `56326da` (docs after PRs #4 and #5); CI green |
| PR #6 (Sprint 5 API v1.2) | Open against `main`, based on the current `main`, CI green, mergeable |
| PR #7 (Sprint 5 dashboard) | Open, still stacked on `feat/sprint5-api` (not yet retargeted), CI green |
| Local working tree | On `feat/sprint5-dashboard`, clean except the untracked `.vscode/` (preserved throughout) |
| Neon | PostgreSQL 18.7, revision `37671f2ff250`; migration `c364d60a1537` pending; 21 tables, 2,175 rows, about 10 MB |
| Tests | Backend 193 passed, 9 skipped (PostgreSQL); PostgreSQL 18.7 locally 9 passed; dashboard 19 unit and 14 end-to-end (SQLite) passed; lint, types and the secret check clean |
| Repository | Public on GitHub; no branch protection on `main` |

## Findings

| # | Finding | Severity | Outcome |
|---|---|---|---|
| 1 | Neon's **Data API** role `authenticated` had `SELECT, INSERT, UPDATE, DELETE` on every application table (and `alembic_version`), plus default privileges for future tables; no row-level security | High | **Revoked on Neon 2026-12-21**, after a verified backup and a rehearsal; tested on PostgreSQL. The Data API and Neon Auth are still enabled in the console (PM) |
| 2 | The read-only role's password was set by SQL, so `pg_stat_statements` holds it | Medium | Documented; **rotate before any deployment** (owner, `docs/security.md`) |
| 3 | Authorization was two reading roles in one function; no admin role, no design for athletes, no deny-by-default for new routes | Medium | Central authorization with one rule per route, deny by default, a documented matrix tested route by route and role by role; athletes off until approved |
| 4 | No rate limiting; default SQLAlchemy pool; no pool timeouts | Medium | Rate limits per user and per address, a bounded pool with timeouts, `503 database_busy` |
| 5 | The health route needed a token, so hosts could not probe it | Low | `/livez` and `/readyz` without a token, giving no detail |
| 6 | **Engine race:** concurrent first requests each created an engine and pool, exceeding the read-only role's 10 connections (found by the new end-to-end tests on PostgreSQL) | Medium | Fixed with a lock; regression test |
| 7 | **Fingerprint depended on the session's time zone:** a reload from another time zone, or a restored backup, recorded a data change that was not one (found while verifying the backup) | Medium | Fixed (timestamps in UTC); PostgreSQL regression test. Neon's fingerprint was unaffected |
| 8 | A loader that crashed left its load `running` forever, and nothing stopped two loads at once | Low | One load at a time (advisory lock, works through Neon's pooler); interrupted loads are resolved |
| 9 | CI ran only on pull requests and pushes to `main`. It had no dependency scan, no history-wide secret scan and no coverage, and ran the end-to-end tests on SQLite only | Medium | CI on every push: gitleaks (full history), pip-audit, npm audit, migration checks, coverage gates, end-to-end tests on PostgreSQL through the read-only role, one aggregate required check |
| 10 | No branch protection on `main` | Medium | Settings documented (`docs/contributing.md`); **repository administrator** to apply |
| 11 | Secrets in history? | Info | gitleaks over the full history (59 commits on 2026-12-22): none. The only match is Clippd's public Supabase "anon" key inside the saved Clippd pages (source documents), allowlisted narrowly |
| 12 | Migrations and `pg_dump` used Neon's pooled host, which Neon advises against | Low | The runbooks now use the direct host. The migration and backups were verified correct regardless (fingerprints, counts, restores) |
| 13 | Neon Free keeps 6 hours of history for restores | Medium (risk) | Verified backups before and after the migration; a backup-and-verify script and runbook |
| 14 | Documentation had no index, runbooks, decision records or data dictionary, and several statements were out of date | Medium | Restructured (`docs/index.md`); every link checked |
| 15 | An unused test dependency; 3.3 MB of screenshots | Low | Removed; screenshots compressed losslessly to 2.4 MB (pixels verified identical) |
| 16 | 2023-24 and post-2024-25 data missing; Clippd permission outstanding | Blocker (external) | Source register and a follow-up draft prepared for the PM (`docs/data-sources.md`, `docs/clippd-access.md`) |

## What was done, in order

1. **Pull requests:**
   - **#6** merged (merge commit `c446a06`, `main` CI green).
   - **#7**'s reviewed head `f67e030` merged by merge commit `dd2dc03` (`main` CI green). Deleting #6's head branch was meant to let GitHub retarget #7; GitHub closed #7 instead. The branch was restored at the same commit. #7's record shows "closed", but its full content is on `main`; nothing was force-pushed or rewritten.
2. **Neon** (approved migration):
   - Read-only inspection; backup with `pg_dump` 18.7; restore into PostgreSQL 18.7 with counts, indexes, privileges and fingerprint verified.
   - Rehearsal on that copy: upgrade, check, grant, privileges, unchanged data, loads, downgrade and upgrade.
   - Applied: the Data API grant removal, migration `c364d60a1537`, and the `data_load` grant.
   - Verified, then backed up again and verified that backup (`docs/runbooks/database-migrations.md`).
3. **Fingerprint:** the time-zone fix (found in step 2).
4. **API production-readiness layer** (API v1.3): settings that fail closed, authorization, rate limits, the pool, probes, `/me`, `/admin/runtime`, request ids, security headers, structured logs.
5. **Loads:** the load lock and interrupted-load resolution.
6. **Dashboard:** the Clerk token seam, sign-in, access and rate-limit states, and an account-aware shell.
7. **CI** upgrade; the engine-race fix (found by the new end-to-end tests).
8. **Load tests** and staging targets (`docs/performance.md`).
9. **Hosting research** from official sources (`docs/hosting-comparison.md`).
10. **Documentation** restructure and repository cleanup.

## Tests at the end of Sprint 6

| Suite | Start of sprint | End of sprint |
|---|---|---|
| Backend (SQLite and unit) | 193 passed | 387 passed |
| PostgreSQL 18.7 integration | 9 passed | 12 passed |
| Backend coverage | not measured | 95% overall; 99% for the critical modules (gate: 90%) |
| Dashboard unit and component | 19 passed | 26 passed; `frontend/src/lib` 96% of lines (gate: 80%) |
| End to end | 14 passed on SQLite | 15 passed on PostgreSQL 18.7 through the read-only role |
| Load tests | — | 4 scenarios (`docs/performance.md`) |
| CI | 3 jobs | 4 jobs and an aggregate required check, all green on the Sprint 6 branch |

## Status of each requirement

- **Implemented and verified:**
  - **Locally:** everything in "What was done".
  - **On Neon:** the migration, the grants, the Data API revocation and the backups.
  - **In CI:** the pipeline.
- **Implemented but not externally configured:**
  - Clerk sign-in (no Clerk application). The API's token checks are tested with a test identity provider, not live.
  - The dashboard's Clerk wiring (a seam with exact steps).
  - The staging environment (no host).
  - Monitoring and provider usage alerts (no host).
  - Branch protection (repository setting).
- **Tested in staging:** nothing; there is no staging deployment.
- **Blocked, waiting on others:**
  - Live authentication (Clerk application).
  - Staging deployment (hosting decision).
  - Athlete access (policy).
  - New data for 2023-24 onward (Clippd's reply, or a new official source approved by the PM).
  - The Royal Ka'anapali scorecard.
- **Deferred:** a response cache (not needed; ADR-004); a shared rate-limit store (one instance); mixed-effects models (too little data).

## Decisions for the project manager

1. **Hosting:** approve a provider and plan (`docs/hosting-comparison.md`, `docs/decisions/ADR-003-hosting.md`). Recommendation: Vercel Hobby and Render free, after confirming Vercel's "personal or non-commercial use" term.
2. **Clerk:** create the application (invite-only), the roles and the `asa-golf-api` template (`docs/security.md`); then share the Frontend API URL.
3. **Athlete access:** what may an athlete see, and how is her account linked to her player record? Until then athletes are refused.
4. **Neon console:** turn off the Data API and Neon Auth.
5. **Neon console:** rotate the read-only role's password before any deployment. *(Done on 2026-12-23 without console access; see "Closure".)*
6. **GitHub:** enable branch protection on `main` requiring "All required checks" (`docs/contributing.md`).
7. **Clippd:** confirm whether the original request was sent; if so, send the follow-up (`docs/clippd-access.md`). Record the outcome.
8. **Backups:** choose where verified backups are kept besides the owner's machine (university-approved storage).
9. **PR #7's record:** it shows "closed" although its content is merged; leave it, or note it on the PR.
10. **Inviting users and making staging reachable:** only after items 1, 2 and 5.

## Closure (2026-12-23)

Sprint 6 was closed by re-checking GitHub, the repository, Neon and every test suite directly, not by repeating this report.

### Git and pull requests

| Item | State on 2026-12-23 |
|---|---|
| `main` | `dd2dc03` (merge of #7); CI green |
| PRs #1 to #6 | Merged |
| PR #7 | GitHub shows "closed, not merged". Its base was `feat/sprint5-api`, so the head never reached that base; when the base branch was deleted after #6 merged, GitHub closed the PR. Its reviewed, CI-green head `f67e030` is on `main` through merge commit `dd2dc03`, whose message records this. No content is missing |
| Branches of PRs #1 to #7 | Every commit is contained in `main` (`git rev-list main..<branch>` is empty for all seven) |
| `feat/sprint6-production-readiness` | The 14 Sprint 6 commits plus this closure record; CI green (runs 30 and 31). **Merged into `main` on 2026-12-23** with a merge commit, at the owner's request and without a pull request (none could be opened: the GitHub CLI had no login). The branch was then deleted |

### Verification on 2026-12-23

| Check | Result |
|---|---|
| Backend, local PostgreSQL 18.7 | 399 passed (387 unit and API, 12 PostgreSQL); coverage 95.4% |
| Dashboard | Lint and types clean; 26 unit tests passed (`src/lib` 96% of lines); production build; 15 end-to-end tests passed on PostgreSQL 18.7 through the read-only role |
| Secrets | `scripts/check_secrets.sh`: none. gitleaks over the full history (69 commits): no leaks |
| Neon | Revision `c364d60a1537`; 22 tables, 2,175 rows, fingerprint `99b77c01…` (unchanged since 2026-12-21) |
| The API's database role | `.env` and the API use `asa_golf_api_readonly`: no write privilege on any table, read-only sessions by default, 10-second statement timeout, at most 10 connections |
| Backups | New backup `20261223T192912Z` taken and **restored into PostgreSQL 18.7 with revision, row counts and fingerprint matching**; the 2026-12-21 post-migration backup restored and matched again |
| Read-only role password | **Rotated on 2026-12-23** (method in `docs/security.md`). The new password works on the pooled and direct hosts, the old one is refused on both, and `.env` is now readable by its owner only (mode 600) |
| Neon Data API and Neon Auth | **Still enabled** in the Neon console: their roles (`authenticator`, `anonymous`, `authenticated`, `neon_auth`), schemas (`neon_auth`, `auth`, `pgrst`) and the `pg_session_jwt` extension exist. Their grants on the application tables stay revoked |

### Status of Sprint 6

- **Completed and verified:** everything in "What was done", the backups, the password rotation and the checks above.
- **Merged:** the Sprint 6 branch, into `main` on 2026-12-23 (merge commit, at the owner's request; no pull request).
- **Awaiting the project manager or an owner login:**
  - Neon console: turn off the Data API and Neon Auth (no console access during closure).
  - GitHub: branch protection on `main` (repository administrator).
  - Hosting approval, Clerk invitations and athlete policy: carried into Sprint 7.
- **Obsolete branches:** the seven branches above were deleted on 2026-12-23, each after checking that `main` contains all of its commits; their pull requests keep their history.
