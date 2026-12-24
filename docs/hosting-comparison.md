# ASA Golf: Hosting Comparison for a Restricted Staging Deployment

> **Update 2026-12-24 (Sprint 8):** the audience is now the whole club with open registration (tens of accounts rather than 5 to 15 invited staff), still far below the free allowances; current limits and costs are in `docs/sprint-8-operational-deployment.md`, section 10.
>
> **Update 2026-12-23:** the dashboard and the API now run as two Vercel Hobby projects (`docs/decisions/ADR-003-hosting.md`, `docs/deployment.md`). Vercel's Python runtime now runs FastAPI natively, which removed the main reason for a separate API host below; the Hobby use-terms question remains for the project manager. The rest of this page is the 2026-12-22 research, kept for the alternatives.

Prepared 2026-12-22 from the providers' official documentation (accessed that day; links below). **Nothing has been chosen or provisioned.** Selecting a provider, adding a payment method, and making anything reachable from the internet need the project manager's approval (`docs/sprint-6-audit.md`, "Decisions for the project manager").

Providers change their free tiers often. Recheck every figure on the linked page before deciding. "Unverified" means the figure was not on an official page that could be read.

## What has to be hosted

| Part | What it is | Needs |
|---|---|---|
| Dashboard | Next.js 16 server (Server Components call the API from the server) | A Node.js runtime; HTTPS; Clerk sign-in once wired |
| API | FastAPI on uvicorn, one process, read-only | A long-running Python process or container; HTTPS; secrets for the read-only database URL |
| Database | Neon PostgreSQL 18.7, in use since Sprint 1 | Stays on Neon |
| Sign-in | Clerk (PM decision, 2026-12-20) | An application, invite-only access, a JWT template |

### Expected monthly usage (staging)

Assumptions:
- **Users:** 5 to 15 invited staff, about 20 dashboard pages per person per working day.
- **API calls:** a page makes about 4.6 API calls (measured: 23 calls for 5 pages).
- **Response size:** an API response averages about 10 KB (measured in the load tests).

| Measure | Estimate | Generous ceiling (×10) |
|---|---|---|
| Dashboard pages | 6,600 / month | 66,000 |
| API requests | 30,000 / month | 300,000 |
| API data out | 0.3 GB / month | 3 GB |
| Dashboard data out (HTML, scripts) | 1 to 2 GB / month | 15 GB |
| Database storage | 10 MB (`pg_database_size`, 2026-12-21) | 100 MB |
| Database compute | 10 to 30 CU-hours / month if it may sleep (below) | — |

## Providers

### Vercel (dashboard): Hobby plan

| Figure | Value | Source |
|---|---|---|
| Price | Free | [Hobby plan](https://vercel.com/docs/plans/hobby) |
| Fast data transfer | 100 GB / month | same |
| Function invocations | 1,000,000 / month | same |
| Active CPU / provisioned memory | 4 CPU-hours / 360 GB-hours a month | same |
| Over a limit | The feature pauses; usually 30 days before it can be used again; a paused team does not resume on its own | same; [Fair use](https://vercel.com/docs/limits/fair-use-guidelines) |
| Permitted use | "You shall only use the Services under a Hobby plan for your personal or non-commercial use" | [Terms §4](https://vercel.com/legal/terms) |
| Password protection | Not available on Hobby (Pro: $20 per month per project) | [Deployment protection](https://vercel.com/docs/deployment-protection) |
| Protecting all deployments | Available on all plans, with Vercel Authentication: only members of the Vercel team | same |

- **Access restriction on Hobby:** the dashboard's own Clerk sign-in (invite-only). Vercel Authentication would admit only the Vercel account's members, not coaches.
- **Use terms:** whether an internal tool for a university team counts as "non-commercial" is for the project manager (and, if needed, the university) to confirm.
- **Python:** Vercel can run Python functions, but the API is designed as one long-running process (pool, in-memory rate limits). It belongs on a service host. *(2026-12-23: superseded. Vercel runs FastAPI apps natively; the pool and rate limits work per instance, which is acceptable at this scale. See ADR-003.)*

### Render (API, or both): Free web service

| Figure | Value | Source |
|---|---|---|
| Price | Free; cheapest always-on instance (Starter, 512 MB, 0.5 CPU) $7 / month | [Pricing](https://render.com/pricing) |
| Instance | 512 MB RAM, less than 1 CPU, one instance only (no scaling) | same; [Free](https://render.com/docs/free) |
| Instance hours | 750 per workspace per month; a sleeping service uses none; when they run out, every free service is suspended until the month ends | [Free](https://render.com/docs/free) |
| Spin-down | After 15 minutes without inbound traffic; waking takes about one minute | same |
| Bandwidth | 5 GB / month included on the Hobby workspace, then $0.15/GB; without a payment method, free services are suspended for the rest of the month | [Pricing](https://render.com/pricing), [Free](https://render.com/docs/free) |
| Build pipeline minutes | Included amount: unverified | [Free](https://render.com/docs/free) |
| TLS, custom domains | Managed TLS and custom domains on free services | same |
| Other | Ephemeral filesystem; may restart at any time; may suspend a free service that sends unusually much traffic to external services | same |

- **Cold start:** the first request after 15 idle minutes waits about a minute. The dashboard's server-side call can time out meanwhile; the page then shows "API unavailable" until a reload.
- **Instance hours:** two free services kept awake around the clock need about 1,440 hours, more than the 750 available. Let them sleep (see the quota plan below).

### Railway

| Figure | Value | Source |
|---|---|---|
| Free plan | "$5 of free usage per month and no credit card"; for "small apps that can sleep when idle" | [Plans](https://docs.railway.com/reference/pricing/plans) |
| Hobby plan | For "personal projects"; price and included usage: unverified | same |
| Sleep, memory and CPU caps on Free | Unverified | same |

### Fly.io

| Figure | Value | Source |
|---|---|---|
| Free plan | $1 of credit to start, then $5 of usage per month once a card is added | [Free plan](https://fly.io/docs/about/free-plan/) |
| A small always-on machine | shared-cpu-1x, 512 MB, running continuously: about $3.69 / month | [Pricing](https://fly.io/docs/about/pricing/) |
| Stopped machines | Only root filesystem storage is billed ($0.15/GB-month) | same |

Two always-on machines (API and dashboard) would cost more than the $5 monthly usage. A payment method is required for the monthly usage.

### Google Cloud Run

| Figure | Value | Source |
|---|---|---|
| Free tier (request-based billing, us-central1) | 2 million requests, 180,000 vCPU-seconds and 360,000 GiB-seconds a month | [Pricing](https://cloud.google.com/run/pricing) |
| Free tier (instance-based billing) | 240,000 vCPU-seconds and 450,000 GiB-seconds a month | same |
| Billing account | Required for Google Cloud services (not confirmed on the pricing page) | unverified |

Cloud Run scales to zero with short cold starts and has ingress controls and IAP for restricting access. But it needs a Google Cloud billing account (a payment method), container images, and more set-up. That is a cost and complexity decision for the project manager.

### Neon (database, already in use): Free plan

| Figure | Value | Source |
|---|---|---|
| Compute | 100 CU-hours per project per month; autoscaling up to 2 CU | [Plans](https://neon.com/docs/introduction/plans) |
| Storage | 1 GB per project | same |
| Public network transfer | 5 GB per project per month; above it the compute is suspended (HTTP 402) until the next billing period or an upgrade | same |
| Scale to zero | Always on: computes suspend after 5 minutes without activity; cannot be disabled | same |
| Point-in-time restore | Up to 6 hours, at most 1 GB of change history per project | same |
| Branches | 10 per project | same |
| Pooler | Up to 10,000 client connections; each user and database pool up to 90% of `max_connections` | [Connection pooling](https://neon.com/docs/connect/connection-pooling) |
| Pooled connections are not for | Schema migrations, `pg_dump`/`pg_restore`, session-level advisory locks, `SET` session state | same |

- **Restore window:** six hours is a short window. The project's own verified backups (`docs/runbooks/backup-and-restore.md`) are the real recovery path.
- **Direct connections:** use the direct host (without `-pooler`) for migrations and backups, as Neon advises.
- **Keeping the database awake:** an uptime monitor that queries the database every few minutes stops scale-to-zero. That is about 180 CU-hours a month even at 0.25 CU, beyond the free 100. Monitor `/api/v1/livez`, which never touches the database.
- **Data API:** it is "available on all plans with no separate charge". The project does not use it; its grants on application tables were revoked on 2026-12-21 (`docs/security.md`).

### Clerk (sign-in): Hobby plan

| Figure | Value | Source |
|---|---|---|
| Price | Free, no credit card | [Pricing](https://clerk.com/pricing) |
| Users | 50,000 monthly retained users per application | same |
| Custom JWT templates | Included on Hobby | same |
| Session lifetime | Fixed to 7 days on Hobby | same |
| Invite-only access mode | Available (no paid-plan note) | [Restricting access](https://clerk.com/docs/guides/secure/restricting-access) |
| Allowlist / blocklist | Need a paid plan for production instances; free in development instances | same |
| Template claims | Every JWT-template token includes `azp`, `exp`, `iat`, `iss`, `jti`, `nbf`, `sub`; `{{user.public_metadata.*}}` shortcodes | [JWT templates](https://clerk.com/docs/guides/sessions/jwt-templates) |

### GitHub

| Figure | Value | Source |
|---|---|---|
| Actions minutes | Standard GitHub-hosted runners are free for public repositories | [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) |
| Branch protection | Available for public repositories on GitHub Free, including required status checks | [Protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) |

## Comparison

| | Vercel Hobby | Render Free | Railway Free | Fly.io Free | Cloud Run | 
|---|---|---|---|---|---|
| Fits | Dashboard | API (and dashboard) | API or dashboard | API or dashboard | API and dashboard |
| Payment method needed | No | No (needed to go past included bandwidth) | No | Yes | Yes |
| Idle behaviour | Functions; no instance to wake | Sleeps after 15 min; about 1 min to wake | Sleeps when idle | Machines can auto-stop | Scales to zero; short cold start |
| Access restriction | App sign-in (Clerk); Vercel Authentication admits only team members | App sign-in (Clerk) | App sign-in (Clerk) | App sign-in (Clerk) | App sign-in; IAP / ingress controls |
| Over the free allowance | Feature paused (up to 30 days) | Free services suspended for the month | Unverified | Billed | Billed |
| Use restrictions | Personal or non-commercial use only | None found | Hobby: "personal projects" | None found | None found |
| Upgrade path | Pro | Starter $7/month, always on | Hobby / Pro | Pay as you go | Pay as you go |

## Recommendation (for the project manager's decision)

**Free-tier-first restricted staging:** the dashboard on **Vercel Hobby**, the API on a **Render free web service**, the existing **Neon Free** project, and a **Clerk Hobby** development instance in invite-only mode. It costs nothing, needs no payment method, and every part has managed HTTPS.

Before choosing it, the project manager should accept:
1. **Use terms:** Vercel Hobby's "personal or non-commercial use" covers an internal tool for a university team (or choose Render for the dashboard too).
2. **Cold starts:** the API wakes in about a minute after 15 idle minutes. The first page after a pause may show "API unavailable" until a reload. Upgrade path: Render Starter ($7/month) keeps it awake.
3. **No hard spending cap is needed:** no part of this set-up can bill without a payment method. Exceeding an allowance suspends the service instead (see `docs/operations.md`).

Alternatives, if the trade-offs above are not acceptable:
- **Render for both** (two free services, both sleeping). This avoids Vercel's use terms; both cold-start.
- **Cloud Run** for both, with short cold starts and IAP. It needs a billing account and budget alerts, and more set-up.

### Recommended configuration (when approved)

| Setting | Value |
|---|---|
| API start command | `uvicorn asa_golf.api.app:app --host 0.0.0.0 --port $PORT --no-proxy-headers --no-access-log --timeout-graceful-shutdown 20` |
| API environment | `ASA_GOLF_ENVIRONMENT=staging`, `ASA_GOLF_AUTH_MODE=oidc` and the Clerk variables, `ASA_GOLF_ALLOWED_HOSTS=<the API's host name>`, `ASA_GOLF_API_DATABASE_URL` (secret; the rotated read-only role, pooled host), `ASA_GOLF_OIDC_AUTHORIZED_PARTIES=<the dashboard's origin>`; never `DATABASE_URL` |
| Health check (host) | `/api/v1/livez` |
| Uptime monitor | `/api/v1/livez` at most every 10 minutes, or none, so the API may sleep (instance hours) and the database may suspend (CU-hours) |
| Trusted proxies | The host's proxy address range, once confirmed from its documentation or a staging smoke test (`docs/operations.md`) |
| Dashboard environment | `ASA_GOLF_API_URL=https://<api host>`, `ASA_GOLF_DASHBOARD_AUTH=clerk` once Clerk is wired, Clerk keys as secrets |
| Region | US East (Ohio), near Neon's `us-east-2`, wherever the host offers it |

The full checklist is in `docs/deployment.md`, and the quota safeguards are in `docs/operations.md`.
