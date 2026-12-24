# ASA Golf: Operations

How to run, configure and watch the API and dashboard. Deployment steps are in `docs/deployment.md`; procedures for specific situations are in `docs/runbooks/`.

## Environment variables

Everything is read at start-up. An invalid value stops start-up with a message that names the variable but never its value (`asa_golf/api/settings.py`, `asa_golf/api/security.py`).

### API

| Variable | Default | Meaning |
|---|---|---|
| `ASA_GOLF_ENVIRONMENT` | `local` | `local`: this machine only. `staging`: the restricted deployment; refuses to start unless the rules in `docs/security.md` hold |
| `ASA_GOLF_API_DATABASE_URL` | — | The read-only role's connection string (secret). Required in staging |
| `DATABASE_URL` | — | The database owner (secret). Used by migrations, loaders and backups. The local API falls back to it; staging refuses to start if it is set |
| `ASA_GOLF_AUTH_MODE` | `local` | `local` or `oidc` (required in staging) |
| `ASA_GOLF_OIDC_ISSUER`, `ASA_GOLF_OIDC_AUDIENCE`, `ASA_GOLF_OIDC_JWKS_URL` | — | Clerk's issuer, `asa-golf-api`, and the JWKS URL (https) |
| `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` | empty | Allowed `azp` origins, comma-separated. **Leave empty with this dashboard:** its server mints the tokens through Clerk's Backend API, and those carry no `azp` (verified 2026-12-23), so any value refuses every request |
| `ASA_GOLF_OIDC_ROLES_CLAIM`, `ASA_GOLF_OIDC_PLAYER_ID_CLAIM` | `roles`, `player_id` | Claims that hold the roles and an athlete's player id |
| `ASA_GOLF_OIDC_LEEWAY_SECONDS` | `30` | Clock skew allowed (0 to 120) |
| `ASA_GOLF_OIDC_MAX_TOKEN_LIFETIME_SECONDS` | `900` | Longest accepted token lifetime (30 to 86,400) |
| `ASA_GOLF_OIDC_DEFAULT_ROLE` | empty | Roles every signed-in account has on top of its own. `member`: it reads the golf data (open registration). `member,admin`: it is also an administrator (production since 2026-12-24, the project manager's temporary decision). Empty: an account needs a role in Clerk. Any other value stops start-up; `admin` is never a default without `member` |
| `ASA_GOLF_ATHLETE_ACCESS` | `disabled` | `enabled` only after the project manager approves the athlete policy |
| `ASA_GOLF_ALLOWED_HOSTS` | — | Staging: exact host names the API answers, comma-separated |
| `ASA_GOLF_ALLOW_VERCEL_HOSTS` | `false` | Staging on Vercel: also answer the host names Vercel gives the deployment (`VERCEL_URL`, `VERCEL_BRANCH_URL`, `VERCEL_PROJECT_PRODUCTION_URL`), so preview deployments work without listing each URL |
| `ASA_GOLF_TRUSTED_PROXIES` | empty | Staging: proxy addresses or networks whose `X-Forwarded-For` is trusted. Leave empty on Vercel (see "Proxies and client addresses") |
| `ASA_GOLF_API_DOCS` | on locally, off in staging | Serve `/api/v1/docs` and `/api/v1/openapi.json` |
| `ASA_GOLF_RATE_LIMIT_ENABLED` | `true` | Required in staging |
| `ASA_GOLF_RATE_LIMIT_INSTANCES` | `1` | Instances behind the load balancer; each enforces its share of every limit |
| `ASA_GOLF_RATE_LIMIT_READ` | `300/60s:100` | Per user: catalog and single-record routes (`requests/period:burst`) |
| `ASA_GOLF_RATE_LIMIT_EXPENSIVE` | `120/60s:40` | Per user: routes that compute over every round or event |
| `ASA_GOLF_RATE_LIMIT_ADMIN` | `30/60s:10` | Per user: `/admin/*` |
| `ASA_GOLF_RATE_LIMIT_UNAUTHENTICATED` | `60/60s:20` | Per client address: probes and requests without a token |
| `ASA_GOLF_RATE_LIMIT_AUTH_FAILURE` | `10/60s:5` | Per client address: rejected tokens |
| `ASA_GOLF_DB_POOL_SIZE`, `ASA_GOLF_DB_MAX_OVERFLOW` | `5`, `5` | Connections per instance; the sum must stay below the role's limit (10) divided by the instances. Vercel runs several instances on demand: `2` and `1` there |
| `ASA_GOLF_DB_POOL_TIMEOUT_SECONDS` | `10` | Wait for a free connection, then `503 database_busy` |
| `ASA_GOLF_DB_POOL_RECYCLE_SECONDS` | `300` | Replace connections older than this |
| `ASA_GOLF_DB_CONNECT_TIMEOUT_SECONDS` | `10` | Give up connecting after this |
| `ASA_GOLF_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

The read-only role itself sets `statement_timeout = 10s`, so no query can run longer.

### Dashboard

| Variable | Default | Meaning |
|---|---|---|
| `ASA_GOLF_API_URL` | `http://127.0.0.1:8000` | Where the dashboard's server reaches the API. Read on the server only |
| `ASA_GOLF_DASHBOARD_AUTH` | `none` | `none` (local development against the API's local mode) or `clerk` (sign-in required on every page). Set it for the build too: layouts read it while prerendering |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | — | Clerk's publishable key (`pk_…`). Public: it is in the browser's code |
| `CLERK_SECRET_KEY` | — | Clerk's secret key (`sk_…`, **secret**). The dashboard's server uses it to mint the API token. Without both keys, `clerk` mode shows "sign-in is not configured" |
| `ASA_GOLF_API_TIMEOUT_MS` | `15000` | How long a page waits for the API (1,000 to 60,000) before showing "API unavailable" |

### Tests and tools

| Variable | Meaning |
|---|---|
| `ASA_GOLF_TEST_DATABASE_URL` | A disposable PostgreSQL database whose name contains `test`, for `pytest -m postgres`; Neon hosts are refused |
| `E2E_DATABASE_URL`, `E2E_API_URL` | The end-to-end tests' database, or an API that is already running (`frontend/playwright.config.ts`) |
| `E2E_WEB_PORT`, `E2E_API_PORT` | Ports for the end-to-end tests' servers (defaults 3100 and 8765). Locally a server already on a port is reused, even another project's, so choose free ones if those are taken |
| `E2E_BASE_URL` | The sign-in tests (`npm run e2e:auth`) against a deployed dashboard; with `E2E_API_URL` for its API. Nothing is started |
| `E2E_DEFAULT_ROLES` | The API's default roles that the sign-in tests expect (and give the local API): `member` (default), or `member,admin` against production while everyone is an administrator |
| `E2E_COACH_EMAIL`, `E2E_NO_ROLE_EMAIL` | The sign-in tests' Clerk test accounts (defaults: the `+clerk_test` accounts in `docs/security.md`). The tests also create and delete temporary accounts (`asa-golf-e2e-…@example.com`) through Clerk's Backend API, with `CLERK_SECRET_KEY` |

## Health, readiness and status

| Route | Token | Database | Use |
|---|---|---|---|
| `GET /api/v1/livez` | No | Not touched | The host's health check and any uptime monitor. `{"status": "ok"}` |
| `GET /api/v1/readyz` | No | `select 1`, cached 2 s | Deploy checks. `200 ready` or `503 not_ready`, no detail |
| `GET /api/v1/health` | `read:operations` | `select 1` | Database state (`ok`, `unavailable`, `not_configured`, `busy`) and the API version |
| `GET /api/v1/dataset` | `read:operations` | Yes | Data version, recent loads, season coverage |
| `GET /api/v1/admin/runtime` | `admin` | No | Pool use (`checked_out`, `idle`, `overflow`), rate limits per instance, uptime |

**Do not point a frequent uptime check at `/readyz` or `/health`.** Querying the database every few minutes keeps Neon's free compute from suspending (it suspends after 5 idle minutes) and uses up the free compute hours (`docs/hosting-comparison.md`). The uptime monitor below checks `/livez` every 15 minutes and `/readyz` only twice a day.

## Logs

Each request writes one JSON line to standard error:
```
{"time": "...", "level": "info", "logger": "asa_golf.api", "event": "request", "request_id": "…", "method": "GET",
 "route": "/api/v1/players/{player_id}/summary", "path": "/api/v1/players/12/summary", "status": 200,
 "duration_ms": 41.2, "client": "203.0.113.9", "viewer": "user_2abc"}
```
- **Other events:** `database_error` (exception type only), `database_pool_exhausted`, and `unhandled_exception` (type and stack frames, never the message).
- **Finding a request:** every response carries `X-Request-ID`, and error bodies repeat it as `error.request_id`. Search the logs for it.
- **uvicorn:** run it with `--no-access-log`, so this is the only access log; its own error log stays on.
- **Never logged:** tokens, connection strings, error messages (`docs/security.md`, "Logging and privacy").

## Monitoring and alerts

**Automated (since 2026-12-24):** the "Uptime monitor" workflow (`.github/workflows/monitor.yml`) runs on GitHub Actions at no cost. A failed run is the alert: GitHub emails failed scheduled runs to the person who last changed the workflow's schedule (GitHub → Settings → Notifications → Actions: keep "Email" on for failed workflows). Each check retries before failing, so a cold start does not raise an alarm.

| Check | How often | Fails when |
|---|---|---|
| Dashboard | Every 15 minutes | `/sign-in` does not answer `200` with the ASA Golf page (plain `curl` on `/` gets `404` by design: Clerk answers non-browser requests that way) |
| API alive | Every 15 minutes | `/api/v1/livez` is not `{"status":"ok"}` |
| Authentication layer | Every 15 minutes | `/api/v1/seasons` without a token is not `401 not_authenticated` |
| Sign-in provider | Every 15 minutes | Clerk's published keys (JWKS) cannot be read, so no token could be verified |
| Database | 08:07 and 20:07 UTC, and every manual run | `/api/v1/readyz` is not `ready` after retries |
| Backups | Daily (`.github/workflows/backup.yml`) | The dump, the restore check or the encryption fails |

Run either workflow by hand from the Actions tab ("Run workflow"). GitHub disables scheduled workflows in a public repository after 60 days without activity: re-enable them there. An outside monitor (for example a free UptimeRobot account on `/api/v1/livez` and `/sign-in`) adds checks every 5 minutes and is independent of GitHub; it needs an account, so it is optional.

**From the logs (not automated):** read them with `vercel logs` in the project's directory or in the Vercel dashboard (Logs, filter by status); Hobby keeps runtime logs for a short time only, so look soon after a report. Sign-in failures (wrong passwords, lockouts) are in the Clerk dashboard (Users, and each user's sessions); the API logs every refused token as `401`.

| Signal | Where | Warn | Act |
|---|---|---|---|
| API or dashboard down | The uptime monitor (above) | Any failed run | `docs/runbooks/incident-response.md`, "Outage" |
| Error rate | Logs: share of `5xx` | above 1% over 15 min | `docs/runbooks/incident-response.md` |
| `database_busy` or `database_pool_exhausted` | Logs | any | Check `/admin/runtime`; see "Scaling" |
| `429` from one user or address | Logs | sustained | Normal under abuse; review the limits if a real user is affected |
| Provider usage (below) | Each provider's usage page and e-mail alerts | 75% of a monthly allowance | Quota plan below |

## Quota safety plan

The goal: use the free tiers fully, but never reach a hard stop by surprise. Each provider emails at its own thresholds where it can. This project's thresholds are **warning at 75%** and **critical at 90%** of any monthly allowance. Check the usage pages (Vercel: the team's Usage tab; Neon: the project's Usage page) weekly. The Vercel figures are the Hobby plan's included usage, shared by both projects (https://vercel.com/docs/plans/hobby, read 2026-12-23).

| Allowance (free) | Expected use | Warning (75%) | Critical (90%) | When exhausted |
|---|---|---|---|---|
| Neon compute: 100 CU-hours / month | 10 to 30 | 75 | 90 | Suspension of the compute (unverified for compute; documented for network transfer) |
| Neon network transfer: 5 GB / month | under 1 GB | 3.75 GB | 4.5 GB | Compute suspended, `402`, until next month |
| Neon storage: 1 GB | 10 MB | 750 MB | 900 MB | Writes fail |
| Vercel fast data transfer: 100 GB / month | 1 to 2 GB | 75 GB | 90 GB | Feature paused, usually for 30 days |
| Vercel fast origin transfer: 10 GB / month | under 1 GB | 7.5 GB | 9 GB | Paused |
| Vercel function invocations: 1,000,000 / month | under 40,000 (dashboard and API) | 750,000 | 900,000 | Paused |
| Vercel active CPU: 4 CPU-hours / month | under 1 | 3 | 3.6 | Paused |
| Vercel provisioned memory: 360 GB-hours / month | under 20 | 270 | 324 | Paused |
| Clerk development instance: 100 users | the club (tens of accounts) | 75 | 90 | New sign-ups refused; delete unused accounts, or move to a production instance (needs a domain) |
| GitHub Actions (public repository): CI, the uptime monitor (about 2,900 short runs a month) and daily backups | free on public repositories | — | — | — |
| GitHub artifact storage: encrypted backups (about 40 KB each, 90 kept) | about 4 MB | — | — | — |

Safeguards in place, which work without any provider integration:
- **Rate limits:** per user and per address (`docs/decisions/ADR-004-rate-limiting.md`). One user cannot push more than about 7 requests a second on average.
- **Database:** a bounded pool (10 connections), a 10 s statement timeout, and readiness checks cached for 2 s.
- **Idle time:** probes that never touch the database, so Neon can suspend; Vercel functions cost nothing while idle.
- **Responses:** small (about 10 KB per API response), no media, and `no-store`, so nothing is cached by mistake.

At **warning**: find the cause in the logs (which route, which user or address).

At **critical**, in this order:
1. Lower the rate limits through the environment (no code change; restart).
2. Close sign-up in Clerk (`docs/deployment.md`, "Accounts and access") or remove the noisiest account.
3. Take the staging deployment offline until the next month, or ask the project manager to approve an upgrade.

Never let the API run unauthenticated to save resources.

## Scaling

- **One instance** answers about 200 requests a second (`docs/performance.md`); staging needs a few a second.
- **On Vercel** the API runs as a function: instances start on demand (on 2026-12-23 the first `/readyz` after deployment took 1.6 s, including the first connection to Neon; later probes about 0.2 s) and each instance keeps its own pool and rate-limit buckets. The pool is 2 + 1 there, so up to three concurrent instances stay within the read-only role's 10 connections; Neon's pooler sits in front in any case.
- **More instances** on a host with a fixed count, if ever needed:
  - Use the host's own load balancer.
  - Set `ASA_GOLF_RATE_LIMIT_INSTANCES` to the instance count, so each instance enforces its share of each limit.
  - Divide the pool so that instances × (pool size + overflow) stays below the read-only role's limit of 10. For example, 2 instances × (3 + 2).
  - The API keeps no session state, and authentication is a token check on each request, so any instance can answer any request.
- **Graceful shutdown:** uvicorn stops accepting connections on `SIGTERM` and finishes requests in flight (`--timeout-graceful-shutdown 20`). Then the app closes its pool.

## Proxies and client addresses (staging)

**On Vercel: leave `ASA_GOLF_TRUSTED_PROXIES` empty.** Vercel's Python runtime runs the app behind a local uvicorn that already takes the client's address from the `X-Forwarded-For` header Vercel's edge sets, so the API receives the real address. Verified on 2026-12-23: the `client` field of the deployed API's logs showed the caller's public address, never a loopback one. Requests from the dashboard come from the dashboard's server, so per-user limits (the token's `sub`) are the ones that matter for signed-in use.

On another host, behind its proxy, every request arrives from the proxy's address.
1. Leave `ASA_GOLF_TRUSTED_PROXIES` empty at first. Every unauthenticated request then counts against one shared budget (the proxy's address); signed-in users are limited per user, so they are unaffected.
2. From the host's documentation, or by logging the `client` field during a smoke test, find the proxy's address range.
3. Set it, and confirm that the `client` field shows real addresses.

Run uvicorn with `--no-proxy-headers` so the API's own rule is the only one that reads `X-Forwarded-For`.
