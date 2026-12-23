# ASA Golf: Deployment, Release and Rollback

Status (2026-12-23): **deployed on Vercel**, with Clerk sign-in (a development instance). Anyone can create an account; only accounts given a role see data. Architecture decision: `docs/decisions/ADR-003-hosting.md`.

| | URL | Vercel project |
|---|---|---|
| Dashboard | https://asa-golf-dashboard.vercel.app | `asa-golf-dashboard` (root directory `frontend/`) |
| API | https://asa-golf-api.vercel.app (`/api/v1/…`) | `asa-golf-api` (repository root) |

Both projects are on the project owner's Vercel account (Hobby plan), in region `cle1` (Cleveland, next to Neon's `us-east-2`). They deploy from the Vercel CLI; neither is connected to GitHub, so a push does not deploy anything, and Vercel records no git commit by itself: each deployment carries the commit it was built from in its metadata (`--meta commit=…`, below).

## Components

| Component | What | State |
|---|---|---|
| Database | Neon PostgreSQL 18.7, database `neondb` (us-east-2) | Production data. Migrations at `c364d60a1537` (head), applied 2026-12-21 |
| API | FastAPI app `asa_golf.api.app:app`, through `api/index.py` on Vercel's Python runtime (3.12) | Deployed: `staging` environment (restricted), `oidc` authentication, read-only role |
| Dashboard | Next.js 16 (`frontend/`) | Deployed: `clerk` mode, every page behind sign-in |
| Sign-in | Clerk application "ASA Golf", development instance | Open sign-up (roles granted by an admin), `asa-golf-api` JWT template (`docs/security.md`) |
| Loaders | `python -m asa_golf.ingest` (saved Clippd pages), `python -m asa_golf.historical.load` (official PDFs) | Run by the database owner, by hand; one at a time; every run recorded |
| CI | GitHub Actions (`.github/workflows/ci.yml`) | Every push and pull request |

```mermaid
flowchart LR
  U["User's browser"] -- HTTPS --> D["asa-golf-dashboard (Vercel)<br/>Next.js · proxy.ts: sign-in required"]
  U -. "sign-in" .-> C["Clerk (development instance)<br/>open sign-up"]
  D -- "server to server · HTTPS<br/>Bearer: asa-golf-api JWT (60 s)" --> A["asa-golf-api (Vercel)<br/>FastAPI · staging · oidc"]
  D -. "Backend API: mint template token" .-> C
  A -. "JWKS (published keys)" .-> C
  A -- "read-only role · pooled host" --> N[("Neon PostgreSQL 18.7<br/>us-east-2")]
```

- **The browser never calls the API.** Pages fetch it from the dashboard's server, so tokens stay on the server and no CORS is needed.
- **The API is reachable on the internet** at its own address, but answers nothing without a valid Clerk token that carries a role, except its two probes.

## Environments

| | `local` (default) | `staging` (the Vercel deployments, preview and production) |
|---|---|---|
| Who can reach the API | This machine only (client address and Host must be loopback) | Its Vercel host names (`ASA_GOLF_ALLOW_VERCEL_HOSTS`) and any listed in `ASA_GOLF_ALLOWED_HOSTS`, over HTTPS |
| Authentication | `local` (the developer) or `oidc` | `oidc` (Clerk), enforced at start-up |
| Dashboard | `none`: no sign-in | `clerk`: sign-in on every page |
| Database role | The read-only role, or the owner's URL as a fallback | The read-only role only; start-up fails if `DATABASE_URL` is set |
| Rate limits | On by default; may be turned off | Must be on |
| API docs | Served | Off unless `ASA_GOLF_API_DOCS=true` |
| Athletes | Off | Off until the project manager approves |

`staging` is the API's name for its restricted, deployed mode; Vercel's "Production" deployment runs in it too. There is no public mode. Every variable is described in `docs/operations.md`.

## Configuration on Vercel

Set for both Production and Preview (`vercel env ls` in each project shows them). Values marked secret are stored as Vercel **sensitive** variables: write-only, never shown again.

**`asa-golf-api`:**

| Variable | Value |
|---|---|
| `ASA_GOLF_ENVIRONMENT` | `staging` |
| `ASA_GOLF_AUTH_MODE` | `oidc` |
| `ASA_GOLF_OIDC_ISSUER` | `https://crucial-anteater-8018.clerk.accounts.dev` (the Clerk instance's Frontend API; not a secret) |
| `ASA_GOLF_OIDC_AUDIENCE` | `asa-golf-api` |
| `ASA_GOLF_OIDC_JWKS_URL` | `https://crucial-anteater-8018.clerk.accounts.dev/.well-known/jwks.json` |
| `ASA_GOLF_ALLOW_VERCEL_HOSTS` | `true` |
| `ASA_GOLF_DB_POOL_SIZE`, `ASA_GOLF_DB_MAX_OVERFLOW` | `2`, `1` |
| `ASA_GOLF_API_DATABASE_URL` | **Secret:** the read-only role on Neon's pooled host (rotated 2026-12-23) |

Never set `DATABASE_URL` (staging refuses to start), `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` (the dashboard's tokens carry no `azp`; every request would be refused) or `ASA_GOLF_TRUSTED_PROXIES` (Vercel's runtime already supplies the client address; `docs/operations.md`).

**`asa-golf-dashboard`:**

| Variable | Value |
|---|---|
| `ASA_GOLF_DASHBOARD_AUTH` | `clerk` |
| `ASA_GOLF_API_URL` | `https://asa-golf-api.vercel.app` |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | The Clerk instance's publishable key (`pk_test_…`; public) |
| `CLERK_SECRET_KEY` | **Secret:** the Clerk instance's secret key (`sk_test_…`) |

To add or change one, from the project's directory (repository root for the API, `frontend/` for the dashboard), with the value on standard input so it never appears in the shell history:

```
printf '%s' '<value>' | npx vercel env add ASA_GOLF_ENVIRONMENT --environment production,preview --yes --no-sensitive --force
<command that prints the secret> | npx vercel env add CLERK_SECRET_KEY --environment production,preview --yes --sensitive --force
```

A change takes effect at the next deployment.

## Deploying

Prerequisites: the Vercel CLI signed in to the account that owns the projects (`npx vercel login`), and each directory linked once (`npx vercel link --yes --project asa-golf-api` at the root; the same with `--project asa-golf-dashboard --cwd frontend`). Linking writes `.vercel/` and a short-lived `VERCEL_OIDC_TOKEN` into `.env.local`; both are git-ignored.

Deploy from a clean checkout of the commit you mean to release (normally `main`), so the deployment's recorded git commit is the released one:

```
git switch main && git pull && git status --short        # must print nothing
SHA=$(git rev-parse HEAD)
npx vercel deploy --yes --meta commit=$SHA --meta branch=main                   # API preview: prints its URL
(cd frontend && npx vercel deploy --yes --meta commit=$SHA --meta branch=main)  # dashboard preview
```

1. **Check the previews.** Deployment URLs other than the production domains are behind Vercel Authentication (the account's members only; checked 2026-12-23: they redirect to Vercel's login): `npx vercel curl <preview url>/api/v1/readyz` for the API. The dashboard preview calls the production API (its `ASA_GOLF_API_URL`); to test an API change first, deploy the dashboard preview with `--env ASA_GOLF_API_URL=<API preview URL>` and test through `npx vercel curl`.
2. **Promote** the tested previews, API first: `npx vercel promote <API preview URL> --yes`, then `(cd frontend && npx vercel promote <dashboard preview URL> --yes)`. On Hobby, promoting builds a new production deployment from the preview (with the production variables); the metadata is kept. Or deploy straight to production with `npx vercel deploy --prod --yes --meta commit=$SHA`.
3. **Verify production:**
   - `curl https://asa-golf-api.vercel.app/api/v1/livez` → `200 {"status":"ok"}`; `/readyz` → `200 {"status":"ready"}`; `/seasons` without a token → `401 not_authenticated`.
   - The sign-in tests against the deployment (they create no data; they sign in as the Clerk test accounts):

     ```
     cd frontend && E2E_BASE_URL=https://asa-golf-dashboard.vercel.app E2E_API_URL=https://asa-golf-api.vercel.app npm run e2e:auth
     ```

   - **Which commit is live:** `npx vercel api /v13/deployments/asa-golf-dashboard.vercel.app` (and the same for `asa-golf-api.vercel.app`) shows `meta.commit`; it must be the released commit. (`vercel inspect` does not show it.)

The build itself is checked by Vercel's builders; it can be reproduced offline with `npx vercel build` in a copy of the uploaded files (`.vercelignore` lists what is left out).

## Giving people access

**Sign-up is open** (since 2026-12-23): anyone can create an account at `/sign-up`, with an email address and password or with Google. **A new account sees no golf data**: it has no role, so every page shows "No access" until someone with access to the Clerk application gives it one. Users cannot set their own role (it lives in public metadata, which only Clerk's dashboard and Backend API can write).

- **Give an account access:** Clerk dashboard → Users → the user → Metadata → Public: `{"roles": ["coach"]}`. Or with the CLI (`npx clerk apps list` shows the application's id):

  ```
  npx clerk users list --app <ASA Golf app id> --instance dev --email-address <person>@ucdavis.edu --json   # the user's id
  npx clerk api /users/<user id>/metadata -X PATCH --app <ASA Golf app id> --instance dev -d '{"public_metadata": {"roles": ["coach"]}}'
  ```

- **Or invite someone with the role already set** (they get an email with a sign-up link):

  ```
  npx clerk api /invitations -X POST --app <ASA Golf app id> --instance dev \
    -d '{"email_address": "<person>@ucdavis.edu", "public_metadata": {"roles": ["coach"]}, "redirect_url": "https://asa-golf-dashboard.vercel.app/sign-up"}'
  ```

- **Roles:** `coach` or `analyst` see the golf data; `admin` sees only operations. A change takes effect within 60 seconds (the template token's lifetime).
- **Remove access:** remove the role, or ban or delete the user in Clerk.
- **Close sign-up again** (invitations only): `npx clerk config patch --app <ASA Golf app id> --instance dev --json '{"auth_access_control":{"sign_up_mode":"restricted"}}' --yes`. The page text in `frontend/src/app/(auth)/layout.tsx` should then say so again.
- **Abuse:** Clerk challenges suspicious sign-ups (its "Challenge suspicious sign-ups" protection, on by default for new applications; check the Clerk dashboard's Protections page). The development instance allows 100 users; delete unknown accounts if it fills up.
- **Test accounts:** `asa-golf-coach+clerk_test@example.com` (coach) and `asa-golf-norole+clerk_test@example.com` (no role) exist for the automated tests. `+clerk_test` addresses never receive email, and only development instances accept them.

## Status of the deployment checklist

| # | Requirement | Status (2026-12-23) |
|---|---|---|
| 1 | Hosting decision | Implemented as two Vercel Hobby projects (ADR-003). **PM:** confirm that Vercel Hobby's "personal or non-commercial use" term covers this tool, or move to Pro |
| 2 | Read-only Neon role for the API | Done (2026-12-20; `data_load` grant 2026-12-21). Password rotated 2026-12-23 (`docs/security.md`) |
| 3 | Neon Data API grants removed | Done 2026-12-21. **Owner, Neon console:** turn off the Data API and Neon Auth |
| 4 | Clerk application: roles in public metadata, `asa-golf-api` JWT template | Done 2026-12-23 (development instance). Sign-up opened the same day. **PM:** give the real users their roles |
| 5 | Dashboard wired to Clerk | Done; tested locally and on the deployment |
| 6 | Athlete access policy | **PM decision.** Athletes are refused until then |
| 7 | Staging settings (hosts, proxies, authorized party) | Done on Vercel (above) |
| 8 | HTTPS only, HSTS | Vercel's managed TLS; HSTS from the API and the dashboard |
| 9 | CORS | None needed: the browser never calls the API |
| 10 | Rate limiting, pool limits, timeouts | Done; per instance on Vercel (`docs/operations.md`) |
| 11 | API docs off in staging | Done (`/api/v1/docs` answers 404) |
| 12 | Logs without secrets | Done (JSON access log; `vercel logs`) |
| 13 | Monitoring: uptime on `/api/v1/livez`, usage alerts at 75% and 90% | **Not set up.** Vercel's usage page for now (`docs/operations.md`) |
| 14 | Backup and restore | Done: verified backups 2026-12-21 and 2026-12-23 (`docs/runbooks/backup-and-restore.md`). Neon Free keeps only 6 hours of history |
| 15 | Branch protection on `main` requiring "All required checks" | **Repository admin:** `docs/contributing.md` |
| 16 | A Clerk production instance (needs a domain the project owns) | Later: the development instance shows a "Development mode" badge and allows 100 users |

## Releasing a change

1. **Code:** changes reach `main` only through pull requests whose "All required checks" passed (`docs/contributing.md`). Merge with merge commits after the project manager authorizes the merge.
2. **Database migrations** (database owner, after approval; `docs/runbooks/database-migrations.md`):
   1. Back up and verify the backup.
   2. Review the SQL (`alembic upgrade <current>:<target> --sql`).
   3. Rehearse on a restored copy.
   4. Apply with the **direct** (non-pooler) owner URL.
   5. Grant the read-only role SELECT on any new table.
   6. Verify.
3. **Data loads** (`docs/runbooks/data-ingestion.md`):
   - One at a time: a second loader stops with "another load is running".
   - Each run is recorded in `data_load`; `python -m asa_golf.loads` shows the history.
4. **API and dashboard:** deploy `main` as in "Deploying" above (preview, check, promote), API first when both changed. Vercel keeps every previous deployment for rollback.

## Rollback

### Application code

- **At once, on Vercel:** `npx vercel rollback` (in the affected project's directory) puts the previous production deployment back; `npx vercel rollback <deployment URL>` chooses one. On Hobby only the immediately previous deployment can be restored this way (Vercel's Instant Rollback documentation); to go further back, promote an older deployment with `npx vercel promote <deployment URL>`, or deploy the older commit again.
- **In the code:** revert the merge commit with a new pull request (`git revert -m 1 <merge commit>`), then deploy `main` again. Never force-push `main`.
- **Offline:** to stop serving entirely (a suspected exposure), remove the production domain from the projects in the Vercel dashboard, or delete the deployment (`npx vercel remove <deployment URL>`). Never disable authentication instead.
- The API only reads, so rolling back code never needs a data change unless the release included a migration.

### Database migrations

Use them only with a verified backup in hand and the project manager's approval. To recover from a data mistake, restoring a backup (or Neon's point-in-time restore, within its 6-hour window on the Free plan) is safer than downgrading. Never test a downgrade on production: rehearse on a restored copy (`docs/runbooks/database-migrations.md`).

| Revision | Downgrade command | What is lost, and how to recover it |
|---|---|---|
| `c364d60a1537` load history and lookup indexes | `alembic downgrade 37671f2ff250` | Drops `data_load` and the three indexes. No golf data is touched (rehearsed 2026-12-21 on a restored copy: same content fingerprint). The API falls back to ingestion times for `data_version`; the loaders refuse to run until the migration is applied again. The history is lost except from a backup |
| `37671f2ff250` historical round totals | `alembic downgrade 237f7fc627f8` | Drops the seven `hist_*` tables and every historical row; the seasons, players, roster memberships and source documents the historical load added stay. Recover: `alembic upgrade head`, then `python -m asa_golf.historical.load` |
| `237f7fc627f8` team results | `alembic downgrade 8007b6d10455` | Drops the team-result tables and the added columns. Recover: upgrade, then re-ingest the saved Clippd pages |
| `8007b6d10455` initial schema | Never in production | Drops everything |

### Data loads

- **One historical event:** as the owner, after approval, run `DELETE FROM hist_event WHERE slug = '<event_id>';`. The delete cascades to its team rounds, player results and held entries; running the loader again restores the event.
- **Historical review decisions:** edit `data/historical/review_decisions.json` and run the loader again. It updates rows in place.
- **Clippd tournaments:** running the ingest for a tournament again replaces its rounds and updates its team results in place.
- **Everything:** restore the latest verified backup (`docs/runbooks/backup-and-restore.md`).
- **After any manual change:** run a loader once, so the load history records the change (as drift) and `data_version` moves.

### Read-only role

Run as the owner, then point the API at another connection (allowed only in the local environment):

```sql
DROP OWNED BY asa_golf_api_readonly;  -- revokes its privileges in this database
DROP ROLE asa_golf_api_readonly;
```

### Authentication

- Switching `ASA_GOLF_AUTH_MODE` back to `local` works only in the local environment; staging refuses to start that way.
- If Clerk or its settings break in staging, take the deployment offline (above). Never disable authentication.
