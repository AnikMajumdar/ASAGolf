# Sprint 7: The Deployed MVP

Prepared 2026-12-23. Sprint 7's aim: a secure, working ASA Golf MVP that the project manager can open, test and show to UC Davis women's golf staff. Sprint 6's closure is in `docs/sprint-6-audit.md` ("Closure").

| | |
|---|---|
| Dashboard | https://asa-golf-dashboard.vercel.app (sign-in required; open sign-up, data only for accounts with a role) |
| API | https://asa-golf-api.vercel.app/api/v1 (every data route needs a Clerk token with a role) |
| Hosting | Two Vercel Hobby projects, region `cle1`; Neon PostgreSQL (us-east-2); Clerk development instance (ADR-003) |

**Status words used below.** *Completed*: built and committed. *Tested*: covered by automated tests that pass. *Deployed*: running on Vercel and checked there. *Awaiting*: needs a person or an approval outside this sprint's reach.

## 1. Product audit (start of the sprint)

| Area | Found | Gap for an MVP |
|---|---|---|
| Pages | Overview, Players (+ player), Tournaments (+ tournament), Historical results (+ event), all on the real API data, with season and data filters, charts, coverage and data-quality notes | None: no rebuild needed |
| Frontend to API | A typed server-side client for every page; no browser calls to the API | No timeout: a slow API would hang a page |
| Authentication | The API's Clerk-token checks and the authorization matrix were built and tested with a test identity provider. The dashboard's token seam failed closed; no Clerk application existed | **P0:** real sign-in and protected pages |
| Error states | Written for local development (they printed `uv run …` commands) | Deployed users need plain messages |
| Deployment | None; the hosting decision was open | **P0** |
| Database | Neon at migration head; 17 round-total events (2021-22, 2022-23) and 2 hole-by-hole events (2024-25); 2023-24, 2025-26 and 2026-27 have no data. No loads recorded in `data_load` since its migration | A data limitation, not a code gap. More data needs Clippd's permission or other official sources |
| Security | Read-only role, revoked Data API grants, rate limits, fail-closed staging mode | The read-only password needed rotating; Neon's Data API and Neon Auth were still on |

## 2. MVP plan: priorities and dependencies

| Priority | Item | Depends on | Result |
|---|---|---|---|
| P0 | Sign-in and protected dashboard | A Clerk application | Completed, tested, deployed |
| P0 | Tournament list, detail and results | (existed) | Completed earlier; tested; deployed |
| P0 | Player performance | (existed) | Completed earlier; tested; deployed |
| P0 | Team performance | (existed) | Completed earlier; tested; deployed |
| P0 | Frontend to backend on the internet | Hosting; sign-in | Completed, tested, deployed |
| P0 | Production error handling (session ended, no role, API waking up, timeouts) | — | Completed, tested, deployed |
| P1 | Historical comparisons, player and team charts, tournament summaries, filters | (existed: team timeline, season cards, player trends, round-by-round field charts, URL filters) | Completed earlier; tested; deployed |
| P2 | More history, advanced statistics, athlete accounts, more roles | Data sources; PM policy | Not started (section 9) |

No P1 feature was added this sprint: the P1 items already existed and worked, and the sprint's effort went to the P0 gaps.

## 3. What was built

- **Sign-in (dashboard):** Clerk's Next.js SDK behind the existing token seam. `src/proxy.ts` requires a signed-in user on every page except `/sign-in` and `/sign-up` (invitations). The dashboard's server asks Clerk once per page render for the user's `asa-golf-api` token (60 s) and sends it to the API; the browser never sees it. Without both Clerk keys the dashboard refuses to start Clerk ("sign-in is not configured") rather than falling back to Clerk's keyless mode. The `(dashboard)` and `(auth)` route groups keep the URLs unchanged.
- **Production UX:** error states without commands or internal messages, the API's request id as a reference, a 15-second API timeout, the signed-in user's name and menu (sign out) in the sidebar and the phone header, security headers, `noindex` and a `robots.txt` that disallows everything (readable without signing in: a preview deployment showed it was first caught by the sign-in proxy, fixed and tested).
- **Clerk application:** "ASA Golf", development instance, sign-up invitation-only at first and **open since 2026-12-23** (on request; a new account has no role and sees no data), the `asa-golf-api` JWT template, two `+clerk_test` accounts for automated tests (`docs/security.md`, "Clerk set-up").
- **API on Vercel:** `api/index.py` (Vercel's FastAPI entrypoint), Python 3.12, `vercel.json`, `.vercelignore` (uploads only the API; never `.env`), and `ASA_GOLF_ALLOW_VERCEL_HOSTS` so each deployment answers its own host names. No other API change; the contract stays v1.3.
- **Deployment:** two Vercel projects with their variables (secrets as sensitive variables), deployed and verified (`docs/deployment.md`).
- **Findings that changed the documentation:**
  - Tokens minted by the dashboard's server carry no `azp`, so `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` must stay empty (the earlier documentation said to set it).
  - Vercel's Python runtime already supplies the real client address, so no trusted proxies are configured.
  - Clerk's testing token aborts the cross-site redirect that a signed-out visit takes on a deployed development instance; the signed-out test runs as a plain browser.
  - CLI deployments carry no git commit, so each one records it with `--meta commit=…`; the deployments API shows which commit is live.
- **Documentation:** the README rewritten for a developer new to the project; deployment, operations, security, architecture, testing, runbooks, ADR-003 and both `.env.example` files updated.

## 4. MVP feature inventory

| Feature | Where | Completed | Tested | Deployed |
|---|---|---|---|---|
| Sign-in, open sign-up, sign-out, account menu | `/sign-in`, `/sign-up`, sidebar | Yes | Unit; sign-in e2e (local and deployed) | Yes |
| Every page protected; API needs a token with a role | `proxy.ts`; API | Yes | Sign-in e2e; API access matrix (all routes × all roles) | Yes |
| Accounts without a role see nothing | All pages | Yes | Sign-in e2e | Yes |
| Team overview: events, finish percentile, strokes vs field, best finish, timeline, season cards, recent results, coverage | `/` | Yes (Sprint 5) | e2e | Yes |
| Tournament list with season and data filters | `/tournaments` | Yes (Sprint 5) | e2e | Yes |
| Tournament results: finish, total, vs field, round by round, the field (teams), UC Davis players by round | `/tournaments/[id]` | Yes (Sprint 5) | e2e | Yes |
| Historical events (official PDFs) and event results, with data-quality notes | `/historical`, `/historical/[id]` | Yes (Sprint 5) | e2e | Yes |
| Player list and player pages (scoring, to par, trends, both datasets) | `/players`, `/players/[id]` | Yes (Sprint 5) | e2e | Yes |
| Missing seasons shown as missing; no invented figures | All pages | Yes | e2e; API tests | Yes |
| Phone, tablet and desktop layouts | All pages | Yes | e2e (no sideways scrolling); checked on the deployment at three sizes | Yes |
| Error handling: session ended, no role, rate limited, API unavailable or slow, not found | All pages | Yes | Unit; e2e (not found) | Yes |
| No secrets or API tokens in the browser | — | Yes | Sign-in e2e (local and deployed); Vercel build output scanned | Yes |

## 5. Deployment architecture

```
Browser ──HTTPS──> asa-golf-dashboard (Vercel, Next.js) ──HTTPS + Bearer (server to server)──> asa-golf-api (Vercel, FastAPI)
   │                       │                                                                         │
   └── sign-in ──> Clerk <─┘ mint token (Backend API)                       JWKS <── Clerk           └── read-only role ──> Neon
```

- **Why two Vercel projects:** the dashboard's target is Vercel, Vercel now runs FastAPI natively, and a second Hobby project needs no new account, costs nothing and starts in seconds rather than Render free's minute. ADR-003 records the alternatives and trade-offs.
- **Security boundary:** the API's own checks. Every data route needs a Clerk token (signature, issuer, audience, 60-second lifetime) and a role; probes reveal nothing; staging refuses to start misconfigured. The database role cannot write.
- **Details:** `docs/deployment.md` (configuration, deploying, rollback, access), `docs/operations.md` (variables, logs, quotas).

## 6. Testing and CI

| Suite | Result (2026-12-23) |
|---|---|
| Backend: unit, API, authorization, operations, PostgreSQL 18.7 integration | 401 passed (12 on PostgreSQL); coverage 95.4% (gate 90%) |
| Lint, types, secret scans | ruff, mypy, `check_secrets.sh`, gitleaks over the full history: clean |
| Dashboard unit and component | 34 passed (26 before); `src/lib` 93% of lines (gate 80%) |
| Dashboard end to end (production build, real API, PostgreSQL through the read-only role, three screen sizes) | 15 passed |
| Sign-in end to end, local (real Clerk, API in oidc mode) | 6 passed |
| Sign-in end to end, **against the deployment** | 6 passed on the final production deployment; plus player, event and not-found pages checked as the coach |
| Production builds | `next build` (both modes); Vercel's own builders for both projects (offline `vercel build`, then on Vercel) |
| Deployed API checks | `livez` and `readyz` 200; data routes 401 without or with a forged token; docs off; security headers present; real client addresses in the logs |
| CI on GitHub | Green on the Sprint 6 branch (runs 30, 31) and on the Sprint 7 branch (run 32 on `6fa59c1`, all five jobs; later pushes run it again) |

## 7. Git and pull requests

State on 2026-12-23:

| Branch | State |
|---|---|
| `main` | `dd2dc03`, unchanged this sprint; CI green |
| `feat/sprint6-production-readiness` | The 14 Sprint 6 commits and the closure record (`4386a49`); CI green. Not merged |
| `feat/sprint7-mvp` | Sprint 6 plus this sprint's work; CI green. Not merged. Production is deployed from its head (each deployment's `meta.commit`) |
| The seven earlier feature branches | Deleted after checking that `main` contains every commit |

**Not merged, because no pull request could be opened:** the GitHub CLI never got a login (four device codes expired unapproved), and the session had no other way to create pull requests. Pushing straight to `main` would skip the reviewed-pull-request rule, so it was not done. To finish, with a GitHub login that can write to the repository:

```
gh pr create --base main --head feat/sprint6-production-readiness --title "Sprint 6: production readiness, and its closure" --body-file <Sprint 6 description>
gh pr create --base main --head feat/sprint7-mvp --title "Sprint 7: the deployed MVP (Clerk sign-in, Vercel, README)" --body-file <Sprint 7 description>
# after "All required checks" passes on each, and the project manager authorizes:
gh pr merge <Sprint 6 number> --merge          # first: merge commit, no squash or rebase
gh pr merge <Sprint 7 number> --merge          # then; it now shows only Sprint 7's commits
git switch main && git pull                     # then redeploy from main: docs/deployment.md, "Deploying"
gh api -X DELETE repos/AnikMajumdar/ASAGolf/git/refs/heads/feat/sprint6-production-readiness   # after both merges
gh api -X DELETE repos/AnikMajumdar/ASAGolf/git/refs/heads/feat/sprint7-mvp
```

Without the CLI: open https://github.com/AnikMajumdar/ASAGolf/compare/main...feat/sprint6-production-readiness?expand=1 (then the same for `feat/sprint7-mvp`), and use "Create a merge commit". Merging both leaves `main` with the same tree as the Sprint 7 head that production runs; redeploying from `main` then records `main`'s commit.

## 8. Outstanding requirements (need a person)

| Item | Who | Why it matters |
|---|---|---|
| Confirm that Vercel Hobby's "personal or non-commercial use" term covers this tool, or move to Pro | Project manager | Terms of the hosting plan |
| Give the real users (coaches, analysts) their roles in Clerk | Project manager, with Clerk access | Anyone can sign up, but only accounts with a role see data; none has one yet except the test coach |
| Turn off the Neon Data API and Neon Auth | Neon owner (console) | Unused services; their grants are already revoked |
| Branch protection on `main` requiring "All required checks" | Repository administrator | Stops untested merges |
| Merge the Sprint 6 and Sprint 7 pull requests, then redeploy from `main` | A GitHub login with write access; the PM's authorization | Production should match `main` |
| Athlete access policy | Project manager | Athletes are refused until then |
| A Clerk production instance and a custom domain | Project manager | Removes the development badge and the 100-user limit |
| Uptime monitoring and usage alerts | Whoever operates the service | None configured yet |

## 9. Known MVP limitations

- **Data coverage:** 2021-22 and 2022-23 (round totals) and two 2024-25 events (hole by hole); nothing for 2023-24, 2025-26 or 2026-27. Clippd collection stays paused until Clippd grants permission (`docs/clippd-access.md`).
- **Clerk development instance:** a "Development mode" badge, 100 users at most, and Clerk's shared Google sign-in credentials.
- **Per-instance limits on Vercel:** rate-limit buckets and the connection pool are per function instance.
- **Cold starts:** an idle API or a suspended Neon compute adds a second or two to the first page; the dashboard waits up to 15 s.
- **Sign-in tests are not in CI:** they need the Clerk secret key as a repository secret (a PM decision).
- **No monitoring or alerting** beyond Vercel's dashboard and logs.
- **Load history:** no loader has run since the load-history migration, so the overview shows no recent loads.

## 10. Recommended next sprint priorities

1. **Merge, redeploy from `main`, and connect the Vercel projects to GitHub** (production deploys from `main` only), after branch protection is on.
2. **Give the coaches their roles** and collect their feedback on the MVP; fix what blocks their use first.
3. **Data:** the 2023-24 to 2026-27 gap (Clippd's reply, or other official sources the PM approves); three recap-only 2022-23 events need official result documents.
4. **Operations:** an uptime check on `/api/v1/livez`, usage alerts, and the sign-in tests in CI with a Clerk test key stored as a repository secret.
5. **Production identity:** a custom domain and a Clerk production instance; decide the athlete policy.
6. **Analytics (P2):** field scoring average per round (needs a schema change), and richer comparisons once more seasons exist.
