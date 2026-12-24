# ASA Golf: Deployment, Release and Rollback

Status (2026-12-22): **not deployed.** Everything runs on a developer's machine. The staging environment is implemented and tested in code, but no host is chosen or provisioned; that, inviting users, and making anything reachable from the internet need the project manager's approval.

## Components

| Component | What | State |
|---|---|---|
| Database | Neon PostgreSQL 18.7, database `neondb` (us-east-2) | Production data. Migrations at `c364d60a1537` (head), applied 2026-12-21 |
| API | FastAPI app `asa_golf.api.app:app` on uvicorn | Local only (`python -m asa_golf.api`); staging mode ready, not deployed |
| Dashboard | Next.js 16 (`frontend/`) | Local only; Clerk sign-in prepared, not wired (no Clerk application yet) |
| Loaders | `python -m asa_golf.ingest` (saved Clippd pages), `python -m asa_golf.historical.load` (official PDFs) | Run by the database owner, by hand; one at a time; every run recorded |
| CI | GitHub Actions (`.github/workflows/ci.yml`) | Every push and pull request |

## Environments

| | `local` (default) | `staging` (not deployed) |
|---|---|---|
| Who can reach the API | This machine only (client address and Host must be loopback) | Exact host names in `ASA_GOLF_ALLOWED_HOSTS`, over HTTPS |
| Authentication | `local` (the developer) or `oidc` | `oidc` (Clerk), enforced at start-up |
| Database role | The read-only role, or the owner's URL as a fallback | The read-only role only; start-up fails if `DATABASE_URL` is set |
| Rate limits | On by default; may be turned off | Must be on |
| API docs | Served | Off unless `ASA_GOLF_API_DOCS=true` |
| Athletes | Off | Off until the project manager approves |

Every variable is described in `docs/operations.md`.

## Before the staging deployment

Each item needs the project manager's approval where marked. Status on 2026-12-22:

| # | Requirement | Status |
|---|---|---|
| 1 | Hosting decision (`docs/hosting-comparison.md`) | **PM decision.** Recommendation: Vercel Hobby (dashboard) + Render free (API) + Neon Free + Clerk Hobby |
| 2 | Read-only Neon role for the API | Done (2026-12-20; `data_load` grant 2026-12-21). Password rotated 2026-12-23 (`docs/security.md`) |
| 3 | Neon Data API grants removed | Done 2026-12-21. **PM:** turn off the Data API and Neon Auth in the Neon console |
| 4 | Clerk application: invite-only, roles in public metadata, `asa-golf-api` JWT template | **PM:** create it (steps in `docs/security.md`), then share the Frontend API URL (not a secret) |
| 5 | Dashboard wired to Clerk (`frontend/README.md`, "Clerk") | Code seam ready; needs item 4 |
| 6 | Athlete access policy | **PM decision.** Athletes are refused until then |
| 7 | Staging environment settings (allowed hosts, trusted proxies, authorized party) | Implemented and tested; values depend on item 1 |
| 8 | HTTPS only, HSTS | Managed TLS on every recommended host; HSTS sent in staging |
| 9 | CORS | None needed: the browser never calls the API |
| 10 | Rate limiting, pool limits, timeouts | Done (`docs/operations.md`) |
| 11 | API docs off in staging | Done (default) |
| 12 | Logs without secrets | Done (JSON access log; `docs/security.md`) |
| 13 | Monitoring: uptime on `/api/v1/livez`, provider usage alerts at 75% and 90% | Configure after item 1 (`docs/operations.md`) |
| 14 | Backup and restore | Done: verified `pg_dump` backups before and after migration `c364d60a1537`, and a rehearsed restore (`docs/runbooks/backup-and-restore.md`). A new backup on 2026-12-23 was restored and verified. Neon Free keeps only 6 hours of history |
| 15 | Branch protection on `main` requiring "All required checks" | **PM (repository admin):** `docs/contributing.md` |

## Deploying the API to staging (once approved)

1. **Host:** create the service from this repository: Python 3.12, install with `uv sync --locked --no-dev`.
2. **Start command:**

   ```
   uv run uvicorn asa_golf.api.app:app --host 0.0.0.0 --port $PORT --no-proxy-headers --no-access-log --timeout-graceful-shutdown 20
   ```

3. **Health check path:** `/api/v1/livez`.
4. **Variables:**
   - Secrets: `ASA_GOLF_API_DATABASE_URL`, the rotated read-only role on the pooled host.
   - Plain: `ASA_GOLF_ENVIRONMENT=staging`, `ASA_GOLF_AUTH_MODE=oidc` with the Clerk variables, `ASA_GOLF_ALLOWED_HOSTS`, `ASA_GOLF_OIDC_AUTHORIZED_PARTIES`.
   - Never `DATABASE_URL`.
5. **Check:**
   - Start-up succeeds; if it refuses, the message names the missing setting.
   - `/api/v1/livez` answers `200`, `/api/v1/readyz` answers `200 ready`, and `/api/v1/seasons` without a token answers `401`.
   - With an invited coach's token, `/api/v1/me` shows `coach`.
6. **Trusted proxies:** set `ASA_GOLF_TRUSTED_PROXIES` (`docs/operations.md`, "Proxies and client addresses").

The dashboard: build with `npm ci && npm run build`; start with `npm run start`; set `ASA_GOLF_API_URL` to the API's HTTPS URL, and Clerk's keys once wired.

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
4. **API and dashboard**, once hosted:
   - Deploy the new version; the host keeps the previous one for rollback.
   - Check `/api/v1/readyz` and a few pages.

## Rollback

### Application code

- Revert the merge commit with a new pull request (`git revert -m 1 <merge commit>`), then redeploy the previous version (on most hosts: "roll back" to the previous deploy). Never force-push `main`.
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
- If Clerk or its settings break in staging, take the API offline. Never disable authentication.
