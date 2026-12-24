# Sprint 8: Final Operational Deployment

2026-12-24. Sprint 8's aim: turn the deployed MVP into a product that any member of the UC Davis Women's Golf club can open, register for and use without a developer. Sprint 7's report is `docs/sprint-7-mvp.md`.

**Status words used below.** *Completed*: built and committed. *Tested*: covered by checks that pass. *Deployed*: running in production and checked there. *Awaiting external access*: needs an account or a decision this sprint cannot reach. *Blocked*: cannot proceed without that.

## 1. Baseline audit (2026-12-24, before any change)

### Already completed (not redone)

| Area | State found | Evidence |
|---|---|---|
| Git | `main` = `dc6a995`, the only branch, local and remote. Sprint 6 (`0dc4079`) and Sprint 7 (`dc6a995`) were merged into `main` with merge commits on 2026-12-23, at the owner's request and without pull requests (no GitHub login was available). No open pull requests | `git branch -a`; GitHub pull request list |
| PR #7 | GitHub shows "closed, not merged" because its stacked base branch (`feat/sprint5-api`) was deleted after #6 merged. Its reviewed head `f67e030` is on `main` through merge commit `dd2dc03` (parents `c446a06`, `f67e030`). Nothing is missing | `git merge-base --is-ancestor f67e030 main`; `docs/sprint-6-audit.md` |
| CI | Run 36 on `dc6a995`: all five jobs green | GitHub Actions |
| Production | Both projects serve `dc6a995` (`meta.commit`), deployed 2026-12-24 00:07 UTC by the CLI; region `cle1`; neither project is connected to GitHub | Vercel deployments API |
| Probes | `/livez` 200, `/readyz` 200, `/seasons` without a token 401, `/docs` 404; dashboard `/sign-in`, `/sign-up`, `/robots.txt` 200 | `curl` |
| Vercel settings | Secrets (`ASA_GOLF_API_DATABASE_URL`, `CLERK_SECRET_KEY`) are *sensitive* (write-only) variables; previews are behind Vercel Authentication (`all_except_custom_domains`); Git fork protection on | Vercel projects API |
| Database | Neon PostgreSQL 18.7 at migration head `c364d60a1537`; 2,175 rows in 22 tables; `data_load` empty | Owner connection, read-only queries |
| Read-only role | `asa_golf_api_readonly`: `SELECT` on 21 tables (not `alembic_version`), no write privilege, cannot create in `public`, read-only sessions, 10 s statement timeout | `has_table_privilege` checks; a `CREATE TABLE` attempt was refused |
| Tests | Backend 389 passed, 12 PostgreSQL tests skipped without a local server; ruff, mypy and the secret check clean. Dashboard lint, types and 34 unit tests pass | Local runs |
| Sign-up | Clerk `sign_up_mode: public`, accounts lock after 10 failed attempts, password at least 15 characters with breach checks | Clerk configuration |

### Outstanding at the start

| Item | Phase |
|---|---|
| A new account has **no role** and sees no golf data until someone with Clerk access grants one. The sprint requires read access by default | 2 |
| No account has the `admin` role. Three Clerk accounts exist: two `+clerk_test` fixtures (`coach`, no role) and the project manager's UC Davis account (`coach`) | 2 (preserve; report) |
| **Neon Data API and Neon Auth are still enabled**: the Data API answers (PostgREST, `401` without a token) and Neon Auth answers `200` with email-and-password sign-up open (0 accounts). Their roles have no table privileges, so no golf data is reachable through them | 1.2 |
| Backups are manual and kept only on the project manager's Mac (latest 2026-12-23) | 1.3 |
| No uptime monitoring or alerting | 1.4 |
| No data for 2023-24, 2025-26 or 2026-27. Official rosters for all three are saved; no official result documents exist for them; Clippd collection is paused pending written permission, and whether the request was sent is not recorded | 3 |
| Vercel Hobby's "personal or non-commercial use" term not yet evaluated for a club-wide rollout | 1.1 / F |
| `main` has no branch protection | 7 |

### Production risks

1. **Clerk development instance in production.** Clerk states development instances have "a more relaxed security posture and are not suitable for production workloads"; they allow 100 users by default and show a "Development mode" badge. A production instance needs a domain the project owns.
2. **`+clerk_test` addresses.** On a development instance anyone can sign in to a `+clerk_test` account with the fixed code `424242`. The two test accounts are documented in this public repository, so they must never hold a role beyond what every account has.
3. **Unused Neon services** (Data API, Neon Auth) widen the attack surface; Neon Auth would accept sign-ups that write rows into the production database.
4. **Single copy of backups** on one laptop; Neon Free keeps 6 hours of history.
5. **Hobby terms:** Vercel may disable Hobby projects without notice (Terms §4), and Hobby is limited to personal or non-commercial use.
6. **No alerting:** an outage would be noticed only by users.
7. **Plain `curl` on the dashboard's `/` answers 404**, because Clerk's protection answers non-navigation requests that way; browsers get the sign-in redirect. Uptime checks must use `/sign-in`.

### External access this sprint does not have

| Access | Needed for | Consequence |
|---|---|---|
| GitHub write API (the GitHub CLI has no login; the connected GitHub tools are read-only) | Opening and merging pull requests, repository secrets, branch protection | Prepared and documented; the project manager completes them |
| Neon console or API key | Turning off the Data API and Neon Auth | Exact steps and a verification script provided |
| Clippd correspondence (email from an official UC Davis account) | The data request | Drafts prepared; the project manager sends them |

Available: the Vercel CLI (project owner), the Clerk CLI (application owner), the database owner's and the read-only role's connection strings (local `.env`), `git push`, and read-only GitHub access.

### Implementation sequence

1. Phase 2 first (code): a default read-only role for every signed-in account, so the rollout does not depend on an administrator.
2. Phase 1 in parallel: off-machine encrypted backups and uptime monitoring as GitHub Actions workflows (free on a public repository), a tested restoration, Neon instructions, Vercel checks.
3. Phase 3: season inventories from official sources, the Clippd status, and the alternatives that need approval.
4. Phases 4 and 5: wording and states for open access; README and operational documentation; the secret audit.
5. Phases 6 and 7: full tests, a pull request, deployment from `main`, production checks as a standard user and as an administrator, the rollout instructions and this report's final sections.

## 2. Decisions taken in the project manager's absence (2026-12-24)

The project manager was asked once, together, about the four points below and was not available. The pragmatic choice for each:

| Question | Choice | Why |
|---|---|---|
| How Sprint 8 reaches `main` | Merged directly with a merge commit, after an independent code review and green CI on the branch; then deployed from `main` | No pull request can be opened from this environment (the GitHub CLI has no login and the connected GitHub tools are read-only). In the same situation in Sprint 7 the owner chose a direct merge; leaving it unmerged would keep new accounts without data. An exception to `docs/contributing.md`, like Sprint 7's |
| Was the Clippd request sent? | Treated as **not sent** | Nothing records it. The development agent sends no external correspondence |
| New data sources | **None approved**: nothing collected | Every route needs the project manager's approval (`docs/historical-seasons-2023-27.md`) |
| Vercel Hobby's non-commercial term | **Unconfirmed**: stays on Hobby; escalated (section 10) | Depends on facts only the project manager knows. **Confirmed by the project manager later that day** (section 15) |

## 3. Phase 1: production infrastructure and security

### 3.1 Vercel

| Check | Result | Status |
|---|---|---|
| Both projects deploy from `main` | By procedure: the CLI deploys a clean checkout of `main` and records its commit (`meta.commit`); neither project is connected to GitHub (unchanged architecture) | Completed; verified at release (section 9) |
| Build settings | `vercel.json` (API: FastAPI, `cle1`, 30 s, excludes non-API files) and `frontend/vercel.json` (Next.js, `cle1`); Node 26.x; deployments run in `cle1` | Verified |
| Environment variables | API: 10 (one sensitive: the read-only database URL), plus `ASA_GOLF_OIDC_DEFAULT_ROLE=member` added 2026-12-24. Dashboard: 4 (one sensitive: the Clerk secret key). No `DATABASE_URL`, no authorized parties, no trusted proxies | Verified |
| Previews and production secrets | Previews share the production variables (needed to check a release before promotion), but every preview URL is behind Vercel Authentication (an anonymous request is redirected to Vercel's login: checked 2026-12-24), secrets are write-only sensitive variables, only the owner deploys (no Git integration; fork protection on), and no secret reaches the browser (the browser-delivered build contains only Clerk's publishable key; the sign-in tests scan every response) | Verified |
| Health | `/livez` 200, `/readyz` 200, data routes 401 without a token, docs 404 | Verified (and monitored, 3.4) |

### 3.2 Neon

| Requirement | Finding | Status |
|---|---|---|
| Data API disabled if unused | **Still enabled**: it answers (`401`, PostgREST). Its roles have no privilege on any table and there is no function in `public`, so it exposes no golf data | Awaiting external access: console steps in `docs/security.md`; `scripts/check_neon_services.py` verifies |
| Neon Auth disabled if unused | **Still enabled**, with email-and-password sign-up open and 0 accounts. A sign-up would write rows into its own schema | As above |
| The API uses the read-only role | `asa_golf_api_readonly`: SELECT on 21 tables, no write, read-only sessions, 10 s timeout, cannot create objects (a `CREATE TABLE` was refused) | Verified |
| No database credentials in the browser | The browser never calls the API or the database; build output and live responses scanned | Verified |
| Writes limited to approved workflows | Only the owner role writes (loaders, migrations, by hand); the API's and the backup's roles cannot | Verified |
| Least privilege | New `asa_golf_backup` role for backups: SELECT on `public` only, read-only, 3 connections, no access to Neon's schemas | Completed, verified |
| Rotated password in use | The read-only role connects with the password rotated on 2026-12-23 (production `/readyz` 200) | Verified |
| No destructive operation | Only additive: one role and its grants | — |

### 3.3 Backups and recovery

- **Strategy** (`docs/runbooks/backup-and-restore.md`): Neon's 6-hour instant restore; a **daily automated backup** on GitHub Actions (dump through `asa_golf_backup`, restore check in the job, AES-256 encryption, 90-day artifacts); manual backups before risky changes.
- **Independent of the laptop:** the workflow runs on GitHub's machines; the copies are GitHub artifacts; decryption needs only the passphrase (to be kept in a password manager) and GnuPG; restoration works on any machine with PostgreSQL 18.
- **Test restoration (2026-12-24):** a fresh backup through the new role restored into an empty PostgreSQL 18.7 and matched its manifest (revision `c364d60a1537`, 2,175 rows in 22 tables, fingerprint `99b77c01…`); the workflow's encryption was rehearsed, the decrypted copy restored and matched again, and a wrong passphrase was refused.
- **Never in Git:** `.gitignore` covers dumps, schema copies, manifests and encrypted archives; the workflow uploads only the encrypted file.
- **Status:** completed and tested. **Awaiting external access:** the two repository secrets (the owner adds them once; until then the scheduled run fails at its first step and emails the owner).

### 3.4 Monitoring

- **Uptime monitor** (`.github/workflows/monitor.yml`): every 15 minutes the dashboard's sign-in page, `/livez`, the API's refusal of requests without a token, and Clerk's signing keys; at 08:07 and 20:07 UTC the database (`/readyz`), so Neon can still suspend. A failed run emails the owner.
- **Application errors and sign-in failures:** from Vercel's logs and the Clerk dashboard (procedures in `docs/operations.md`); no free alerting on log contents.
- **Outage diagnosis and recovery:** `docs/runbooks/incident-response.md`, "Outage".
- **Status:** completed; every check passed against production when run by hand. Scheduled runs start once the workflow is on `main` (GitHub runs schedules from the default branch).

## 4. Phase 2: open registration and access control

**Design.** Registration stays in Clerk (`sign_up_mode: public`, email verified by code, passwords of 15+ characters checked against breaches, lockout after 10 failures, Google). The default role is given by the API, not stored in Clerk: with `ASA_GOLF_OIDC_DEFAULT_ROLE=member`, every verified token gets the new `member` role on top of its own. This needs no webhook, cannot fail for a new account, and keeps roles out of anything a user can write.

| User type | Golf data | Administrative routes | Source of the role |
|---|---|---|---|
| Registered user | All approved data | No | `member`, from the API, for every verified token |
| Coach, analyst | All approved data | No | Clerk public metadata (unchanged) |
| Administrator | All approved data (as a member) | Yes | `admin` in Clerk public metadata only |

- **Preserved:** every existing account and role. No account had `admin` before Sprint 8 and none has it now; the project manager's account keeps `coach`; the owner accounts of Clerk, Vercel and Neon are unchanged.
- **No escalation:** only `member` can be a default (start-up fails on anything else); roles never come from headers, parameters or unsafe metadata; public metadata is not writable from a user's browser (tested from the browser).
- **Status:** completed; tested (unit, access matrix, real-Clerk end to end); deployment in section 9.

## 5. Phase 3: historical data

Summary (details: `docs/historical-seasons-2023-27.md`, `data/historical/season_inventory/`):

| Season | Events (official schedule) | Results available from an approved source | Loaded | Gaps |
|---|---|---|---|---|
| 2023-24 | 10 (9 completed, 1 canceled) | None | None | All 9 completed events; 8 rostered players |
| 2025-26 | 10 completed | None | None | All 10; 8 players |
| 2026-27 | 10 (4 completed, 6 to come) | None | None | The 4 completed events; 7 players |

- **Why:** no official UC Davis result documents exist for these seasons; Clippd (the approved source in principle) needs written permission and the request is not recorded as sent; Golfstat and host-school documents are not approved sources. The official schedule prints team standings (and for 2026-27 team round scores), recorded as printed but not loaded, because loading them would be a new use of the source.
- **Integrity:** the database was inspected first (nothing to remove or re-import); provenance of every saved page is recorded with SHA-256; nothing was estimated.
- **Status:** inventory completed and tested; data acquisition **blocked** on the project manager's source decisions (Clippd first).

## 6. Phase 4: product refinement

| Workflow | Where | Status |
|---|---|---|
| Registration and sign-in (P0) | `/sign-up`, `/sign-in`; account menu | Completed, tested (real Clerk) |
| Navigation, tournament list, detail and results (P0) | `/tournaments`, `/tournaments/[id]`, `/historical/[id]` | Tested (end to end, three sizes) |
| Player and team performance (P0) | `/players`, `/players/[id]`, `/` | Tested |
| Missing data (P0) | Season cards, coverage strip, timeline gaps | Tested; now says why a season is empty |
| Historical comparisons, trends, tournament summaries (P1) | Overview timeline and season cards, player trends | Tested where data exists |

Review as a club member (desktop and phone screenshots of every page): internal wording replaced ("project manager decision", stored decision codes), missing seasons explained on the page, a clipped chart label fixed, and the sign-in pages describe open registration. No dead ends: unknown records show a not-found page (tested); errors show plain messages with a reference.

## 7. Phase 5: documentation and security audit

- **README:** all 14 required sections, updated for the club, open registration, operations and costs.
- **Operational documents:** registration (`docs/club-guide.md`), administrator duties (`docs/administrator-guide.md`), administrator management (`docs/deployment.md`, "Accounts and access"), ingestion and correction (`docs/runbooks/data-ingestion.md`), backup and restore, deployment and rollback, monitoring and troubleshooting, known limitations (section 11).
- **Security audit:** no credential, private host name, provider account or project identifier, or personal email address in tracked files or in the content of any commit (gitleaks over the full history, the project's secret check, and targeted searches). `.env.example` files hold placeholders only. `.gitignore` covers environment files, dumps and backup artifacts, generated files and local tools' caches. No secret was ever committed, so none needed rotating for that reason.

## 8. Phase 6: tests (before release)

| Suite | Result |
|---|---|
| Backend: unit, API, authorization matrix, operations, rate limits, errors, probes, PostgreSQL 18 integration | 429 passed; coverage 95% (critical modules above the 90% gate) |
| Lint, types, secrets | ruff, mypy, the secret check and gitleaks (full history) clean; actionlint clean for the workflows |
| Dashboard unit and component | 35 passed |
| Dashboard end to end (production build, real API, three screen sizes) | 15 passed |
| Sign-in end to end with real Clerk (local API with the default role) | 14 passed: signed-out redirect, open sign-up form, robots, API without token, coach session, account without a role reads as member, registration without invitation, session persistence, wrong password, password reset, self-escalation refused, expired token refused, administrator path, no secrets in the browser |
| Deployed API preview of the branch, real Clerk token for an account without a role | `/me` member; `/seasons` 200; `/admin/runtime` 403 |
| Backup rehearsal and monitor checks | Section 3 |

Production results are in section 9.

## 9. Phase 7: release and production verification (2026-12-24)

| Step | Result |
|---|---|
| Work committed | Eight commits on `feat/sprint8-operational-deployment` (`06abb55` to `2951f7e`) |
| Review | An independent code review of the whole branch: no security or logic problem (no path to `admin`, no default role other than `member`, test clean-up cannot touch real accounts, only encrypted files uploaded, no shell injection). Its one finding, four lines of stale documentation, is fixed in `2951f7e` |
| Pull request | None could be opened (section 2) |
| Merge | `6fe4461` into `main`, a merge commit (parents `dc6a995` and `2951f7e`); `main`'s tree is identical to the reviewed branch head |
| CI | Branch: runs 37, 38 and 39 green; `main`: run 40 green (all five jobs, "All required checks" included) |
| Branches | `feat/sprint8-operational-deployment` deleted after checking that `main` contains it; `main` is the only branch |
| Deployment | Previews built from `main` and checked (API probes; sign-in and sign-up pages with the new text), then promoted, API first |
| **Production commit** | Both production domains serve **`6fe44611e80f90246be392dfe1345d988e846350`** (`meta.commit`, branch `main`), deployed 18:51 UTC |
| Schedules | "Database backup" and "Uptime monitor" registered and active on `main` |

**Production tests (2026-12-24, after promotion):**

| Area | Check | Result |
|---|---|---|
| Availability | Dashboard `/sign-in`, API `/livez` | 200, 200 |
| Database | `/readyz` | 200 `ready` |
| Production build | Both Vercel builds | READY |
| Authentication and registration | The 14 real-Clerk tests against the production URLs (the list in section 8) | **14 passed** |
| Default role | A new account and the account without a role read the data as `member`; Clerk holds no role for them | Passed |
| Privilege escalation | Public metadata not writable from the user's browser; unsafe metadata, headers and parameters ignored; `/admin/runtime` 403 for members | Passed |
| Administrators | A temporary `admin` account read the data and `/admin/runtime` (200), then was deleted | Passed |
| Data loading | Overview, tournaments, players and historical pages render real data for a coach and for a member | Passed |
| Secrets in the browser | No secret key, API token, database URL or API host in any response | Passed |
| CORS | A cross-origin preflight gets no CORS grant (405, no `Access-Control-Allow-Origin`) | As designed: the browser never calls the API |
| Headers | HSTS, `nosniff`, `X-Frame-Options: DENY`, no-referrer, CSP, `no-store` on the API; HSTS, frame and robots headers on the dashboard | Present |
| API documentation | `/docs`, `/openapi.json`, `/redoc` | 404 |
| Rate limits | A burst from one address on one instance: `X-RateLimit-Remaining` 19 to 0, then `429` with `Retry-After: 1` | Passed (limits are per instance: a parallel burst spread over instances was not limited, as documented) |
| Clerk afterwards | 3 accounts with unchanged roles; no temporary account left | Passed |

## 10. Hosting costs and free-tier limits

**Cost today: $0 a month.** No subscription, upgrade or paid service was added in Sprint 8. If a free allowance runs out, the service pauses or refuses (it is never billed); the thresholds and the response plan are in `docs/operations.md`, "Quota safety plan".

| Service | Plan | What limits the club | If it is not enough |
|---|---|---|---|
| Vercel (both projects) | Hobby, $0 | Per month: 1,000,000 function invocations, 4 hours of active CPU, 100 GB of data transfer (read 2026-12-24). A club uses a small fraction. Exceeding a limit pauses the feature, usually for 30 days | Pro: a $20/month platform fee including $20 of usage, plus $20/month per additional member |
| Neon | Free, $0 | Compute hours and a 6-hour restore window; the compute suspends when idle (the first page after a quiet period waits a second or two) | Neon's paid plans |
| Clerk | Free, development instance, $0 | **100 accounts at most**, a "Development mode" label, and Clerk's statement that development instances are not meant for production | A production instance is free up to 50,000 monthly retained users, but needs a domain the club controls (a UC Davis subdomain, or a purchased domain: a yearly cost) |
| GitHub | Free, public repository | CI, the monitor and the backups use Actions at no cost on a public repository. Scheduled workflows stop after 60 days without repository activity; backups are kept 90 days | — |

**Vercel Hobby and non-commercial use (Phase 1.1, acceptance F).** Vercel's Terms of Service (updated 2026-10-19, §4) allow the Hobby plan "for your personal or non-commercial use" only, and Vercel "may shut down and terminate projects or deployments using the Hobby plan without notice". The current documentation no longer defines "commercial". Evaluation for the club: ASA Golf charges nothing, carries no advertising, sells nothing and is not hosted for payment, which is consistent with non-commercial use. It would **not** qualify if anyone is paid to build, run or host it (for example a paid student or staff role whose duties include it), if it carries sponsorship, or if it is operated as a service of a university department rather than for the club. **Status: confirmed by the project manager on 2026-12-24** ("Vercel hobby is perfect"; everything stays on free tiers). If any of the facts above changes, the compliant options are Vercel Pro ($20 a month at least, which needs approval) or a hosting arrangement the university provides. The platform-dependent risk (shutdown without notice) is mitigated by the daily backups and the documented redeploy procedure.

## 11. Known limitations and unresolved issues

| Item | Impact | Owner and next step |
|---|---|---|
| No results for 2023-24, 2025-26, 2026-27 | The newest seasons show "no data" | Project manager: send the Clippd request; decide the other routes (`docs/historical-seasons-2023-27.md`) |
| Clerk development instance | 100 accounts at most; "Development mode" label; relaxed security posture; `+clerk_test` addresses sign in with a fixed code | Project manager: a domain, then a Clerk production instance |
| Neon Data API and Neon Auth still on | Unneeded attack surface (no golf data reachable) | Owner: console steps in `docs/security.md` |
| Backup secrets not set | Automated backups fail until they are set (manual backups still work) | Repository owner: two secrets (`docs/runbooks/backup-and-restore.md`) |
| Every account is an administrator (section 15) | Anyone who registers can read the API's runtime status; any administrative feature added later would be open to all | Project manager: set the default roles back to `member` when the club needs chosen administrators, and always before adding administrative features |
| Vercel Hobby can be shut down without notice (Terms §4) | Downtime until redeployed elsewhere | Accepted (free tiers, PM decision); backups and the redeploy procedure limit the damage |
| No branch protection on `main`; Sprint 8 merged without a pull request | Changes can reach `main` untested | Repository owner: branch protection (`docs/contributing.md`); future changes through pull requests |
| Open registration | The data is as private as creating an account; anyone can read it after signing up | Accepted by the project manager's decision |
| Sign-in tests not in CI | They need the Clerk secret key as a repository secret | Run them before each release (`docs/deployment.md`) |
| Rate limits per Vercel instance; cold starts | A burst may be allowed per instance; the first request after idle is slower | Accepted at this scale (ADR-004) |
| Monitoring is best effort, and **not yet observed on schedule** | GitHub had run neither scheduled workflow by 20:52 UTC on 2026-12-24 (two hours after they were added); it may delay schedules, and pauses them after 60 days without activity | Owner: Actions → "Uptime monitor" → Run workflow once (needs a GitHub login), then confirm scheduled runs appear; if they do not, a free outside monitor (`docs/operations.md`) |
| Error alerting | No alert on log contents (Hobby keeps logs briefly) | Read logs after a report (`docs/operations.md`) |

## 12. Club rollout instructions

For the project manager, once section 9 shows production verified:

1. **Share** https://asa-golf-dashboard.vercel.app and `docs/club-guide.md` (or its content) with the club. Suggested message:

   > ASA Golf, our team's results and performance dashboard, is open to every club member. Go to https://asa-golf-dashboard.vercel.app, choose **Sign up**, and register with your email (you'll get a 6-digit code) or with Google. No invitation is needed. You'll see every season we have data for: 2021-22, 2022-23 and two 2024-25 events so far; newer seasons will appear when their results become available. Please keep what you see within the club. Questions or something that looks wrong: [administrator's name and contact].

2. **Watch the first week:** the account count in Clerk (the development instance allows 100), the monitor's emails, and Vercel's usage page.
3. **Do the owner tasks** in section 11 (backup secrets first, then Neon, branch protection and the Hobby confirmation).
4. **Name an administrator** and give them `docs/administrator-guide.md`. Making their account `admin` is optional (`docs/deployment.md`, "Accounts and access").

## 13. Final report

Status words as at the top: *Completed*, *Tested*, *Deployed*, *Awaiting external access*, *Blocked*.

| # | Item | Result | Status |
|---|---|---|---|
| 1 | Executive summary | Section 14 | — |
| 2 | Final repository state | `main` is the only branch; Sprint 6, 7 and 8 are on it as merge commits; the working tree is clean | Completed |
| 3 | Final `main` commit | The Sprint 8 merge `6fe4461`; then `dd86b6b` (this report) and `814bbb3` (everyone an administrator, section 15), and the documentation commit recording it | Completed |
| 4 | Pull requests and merge commits | No pull request could be opened (section 2). Merge commits: Sprint 6 `0dc4079`, Sprint 7 `dc6a995`, Sprint 8 `6fe4461`. PR #7's "closed" record is explained in section 1 | Completed (exception recorded) |
| 5 | Deleted branches | `feat/sprint8-operational-deployment`, after verification (the Sprint 6 and 7 branches were deleted in Sprint 7) | Completed |
| 6 | CI and tests | CI runs 37 to 40 green; backend 429 passed (95% coverage); dashboard 35 unit and 15 end-to-end; real-Clerk 14 locally and 14 in production (sections 8 and 9) | Tested |
| 7 | Production dashboard | https://asa-golf-dashboard.vercel.app | Deployed, tested |
| 8 | Production API | https://asa-golf-api.vercel.app/api/v1 | Deployed, tested |
| 9 | Production commit | Both projects: `814bbb3165be8a53d4933343686fdc558895efc6` (`main`, section 15); before it `6fe4461` (section 9) | Deployed, verified |
| 10 | Registration and authorization tests | Open registration, default `member` role, administrators, no escalation, expired and forged tokens, a wrong password, password reset, session persistence: all passed in production (section 9). The 10-attempt lockout is Clerk's setting (verified in its configuration, not triggered) | Tested, deployed |
| 11 | Historical data, three seasons | Inventoried from official sources; **no results loaded**: no approved source has them (section 5) | Completed (inventory); **Blocked** (results: the project manager's source decisions) |
| 12 | Data quality and provenance | Existing data unchanged (fingerprint `99b77c01…`); saved pages with SHA-256 and retrieval records; nothing estimated | Completed |
| 13 | Database security audit | Read-only API role verified; new read-only backup role; Data API and Neon Auth still on but expose no table (section 3.2) | Completed; console steps **awaiting external access** |
| 14 | Backup and restoration | Automated, encrypted, restore-checked daily backups built; restoration tested twice on 2026-12-24 (section 3.3) | Completed, tested; **awaiting external access** (two repository secrets) |
| 15 | Monitoring | Uptime monitor registered and active on `main` since 18:48 UTC (section 3.4); every check passed against production by hand. **GitHub had started no scheduled run by 20:52 UTC** (neither workflow; the file on `main` and its attribution are correct) | Deployed; **awaiting external access**: the owner runs it once by hand and checks that scheduled runs follow (section 11) |
| 16 | README and documentation | README, member and administrator guides, runbooks (correction, outage, backups), security, operations, deployment, index | Completed |
| 17 | Hosting costs and free-tier limits | $0 a month; limits and Vercel Hobby evaluation (section 10); the project manager confirmed Hobby and free tiers on 2026-12-24 | Completed |
| 18 | Known limitations | Section 11 | Completed |
| 19 | Club rollout instructions | Section 12, `docs/club-guide.md` | Completed |
| 20 | Operational readiness | Section 14 | — |

## 14. Operational readiness assessment

**ASA Golf is ready for the club to use now.** Any club member can open https://asa-golf-dashboard.vercel.app, register without an invitation, sign in and read every season of verified results the project holds, on a computer or a phone; this was verified in production as a brand-new account. Administrative access cannot be gained by registering. The service costs nothing, runs the reviewed `main`, is checked every 15 minutes, and has a tested way to back up and restore its data.

It is **not yet complete** in four respects, none of which needs more engineering, and each of which has written instructions:

1. **Backups are not yet automatic:** the repository owner must add two secrets (minutes). Until then, the manual procedure and Neon's 6-hour history are the only protection.
2. **The newest seasons have no results:** 2023-24, 2025-26 and 2026-27 stay "no data" until the project manager sends the Clippd request or approves another official source.
3. **Owner-only settings:** turn off Neon's Data API and Neon Auth; protect `main`. (Vercel Hobby was confirmed by the project manager.)
4. **Growth limit:** the Clerk development instance allows 100 accounts and labels itself "Development mode"; a club-owned domain and a Clerk production instance remove both.

Sprint 8 is the last planned engineering sprint. What remains is operation (section 12 and `docs/administrator-guide.md`), the owner tasks above, and data loads once a source is approved, with the existing loaders and runbooks.

## 15. After the release: the project manager's decisions (2026-12-24, afternoon)

The project manager asked for three things: **everyone to have admin access for now**, everything committed and pushed to `main`, and to keep everything on free tiers ("Vercel hobby is perfect").

| Decision | What was done | Verified |
|---|---|---|
| Every account is an administrator, for now | The API's default roles became `member,admin` (`ASA_GOLF_OIDC_DEFAULT_ROLE` on the API's Vercel project, production and preview). Code `814bbb3`: `admin` can be a default only together with `member`; any other role still stops start-up. Clerk is unchanged: the roles come from the API, so every existing and every new account is covered, and nothing needs cleaning up later | `814bbb3` passed CI (run 42); previews checked; **both production domains serve `814bbb3`** (deployed 20:49 UTC). Against production, the 14 real-Clerk tests passed with `E2E_DEFAULT_ROLES=member,admin`: a new account is `admin` and `member`, reads the data and `/admin/runtime`, and still cannot add any role it writes itself. Clerk afterwards: the same 3 accounts and roles |
| Free tiers only; Vercel Hobby | Recorded (section 10); no plan changed | — |
| Everything committed and pushed | `main` holds all of it; the working tree is clean | — |

**What administrator access means today:** one read-only page of the API's own status (`/api/v1/admin/runtime`: version, connection pool, rate limits, uptime; no secrets, no changes). The dashboard has no administrative pages. **Before anything administrative is added**, or when the club wants administrators chosen one by one, set `ASA_GOLF_OIDC_DEFAULT_ROLE` back to `member` and redeploy the API (`docs/deployment.md`, "Accounts and access").

