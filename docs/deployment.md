# ASA Golf: Deployment Requirements, Configuration and Rollback

Status (2026-12-20): **not deployed.** The API runs on one machine only: it refuses every request that is not made on that machine. A shared or public deployment needs the project manager's approval of the hosting decision and of every item in the checklist below.

## Components

| Component | What | State |
|---|---|---|
| Database | Neon PostgreSQL 18.7, database `neondb` | Production data. Migrations at `37671f2ff250`; `c364d60a1537` (load history) awaits authorization |
| API | FastAPI app `asa_golf.api.app:app`, run with uvicorn | Local development only (`python -m asa_golf.api`, bound to 127.0.0.1) |
| Ingestion | `python -m asa_golf.ingest` (Clippd pages) and `python -m asa_golf.historical.load` (official PDFs) | Run by the database owner, by hand |
| CI | GitHub Actions (`.github/workflows/ci.yml`) | Every pull request and every push to `main` |

## Environment configuration

| Variable | Used by | Required | Notes |
|---|---|---|---|
| `DATABASE_URL` | Alembic, ingest, historical load, report | For those tools | The database owner. Never the API's connection in a deployment |
| `ASA_GOLF_API_DATABASE_URL` | API | In any deployment | The read-only role (`docs/api-security.md`), created on Neon 2026-12-20 and set in the local `.env`. Without it the API falls back to `DATABASE_URL` |
| `ASA_GOLF_AUTH_MODE` | API | No (default `local`) | `oidc` for any shared use. An unknown value stops start-up |
| `ASA_GOLF_OIDC_ISSUER`, `ASA_GOLF_OIDC_AUDIENCE`, `ASA_GOLF_OIDC_JWKS_URL` | API | In `oidc` mode | From the Clerk application (values in `docs/api-security.md`). The JWKS URL must be `https` |
| `ASA_GOLF_OIDC_ROLES_CLAIM` | API | No (default `roles`) | The claim that lists `coach`, `analyst` or `player` |
| `ASA_GOLF_TEST_DATABASE_URL` | PostgreSQL tests | No | A disposable database whose name contains `test`. The tests refuse Neon hosts |

Secrets (connection strings, passwords):
- **Deployed:** kept in a secret manager.
- **Locally:** kept in `.env`, which is git-ignored.
- **Never committed:** CI fails the build if a credential is committed (`scripts/check_secrets.sh`).

## Before any shared or public deployment

Every item needs the project manager's approval. Status on 2026-12-20:

| # | Requirement | Status |
|---|---|---|
| 1 | Hosting decision: where the API runs, who operates it, and where HTTPS ends | Not decided |
| 2 | Read-only Neon role created and the API pointed at it | Done 2026-12-20 (approved); the local API uses it. Rotate its password with Neon before deploying (`docs/api-security.md`) |
| 3 | Authentication in `oidc` mode with the identity provider (application, JWT template, roles assigned) | Code and tests ready. Clerk chosen 2026-12-20; its application is not set up yet |
| 4 | Decision on athlete access (the `player` role) | Pending; players are refused until then |
| 5 | Local-only guard replaced by the deployment's allowed host names and trusted proxy settings (`LOCAL_CLIENTS`, `LOCAL_HOSTS` in `asa_golf/api/app.py`) | A deliberate code change, in the deployment pull request only |
| 6 | HTTPS only (TLS at the proxy, HSTS) | Depends on 1 |
| 7 | CORS limited to the dashboard's origin | None sent today |
| 8 | Rate limiting, at the proxy or in the app | Not implemented |
| 9 | `/api/v1/docs` and `/api/v1/openapi.json` disabled or protected (they hold no data but are served without a token) | Not implemented |
| 10 | Logs that never contain tokens or connection strings, kept as university policy requires | The app logs neither; check the host's access logs |
| 11 | Monitoring. `/api/v1/health` needs a token in `oidc` mode, so the monitor needs a service account or a separate liveness check | Decision needed |
| 12 | Backup and restore: Neon's restore window confirmed for the project's plan, and a restore rehearsed on a branch | Not done |

## Releasing a change

1. **Code:** changes reach `main` only through reviewed pull requests with green CI. They are merged with merge commits, in stack order, after the project manager authorizes the merge.
2. **Database migrations** (database owner, with approval):
   1. Read-only checks on Neon: `uv run --env-file .env alembic current` and `alembic check`.
   2. Back up: create a Neon branch (an instant copy) or take a row-level snapshot.
   3. Review the SQL: `uv run alembic upgrade <current>:<target> --sql`.
   4. Apply: `uv run --env-file .env alembic upgrade head`, then `alembic check`. Confirm that every pre-existing row is unchanged.
3. **Data loads:** each run is recorded in `data_load`; check the last row's `status` and `changed`. Dry run first (`python -m asa_golf.historical.load --dry-run`), then the load, then the load again to confirm it changes nothing.
4. **API**, once hosted: deploy the new version, then check `/api/v1/health` and a few routes.

## Rollback

### Application code

- Revert the merge commit with a new pull request (`git revert -m 1 <merge commit>`), then redeploy the previous version. Never force-push `main`.
- The API only reads, so rolling back code never needs a data change unless the release included a migration.

### Database migrations

Use them only with a backup in hand and the project manager's approval. To recover from a data mistake, restoring from a Neon branch or point in time is safer than downgrading.

| Revision | Downgrade command | What is lost, and how to recover it |
|---|---|---|
| `c364d60a1537` load history and lookup indexes | `alembic downgrade 37671f2ff250` | Drops `data_load` (the load history) and the three indexes. No golf data is touched. The API falls back to ingestion times for `data_version`; the loaders refuse to run until the migration is applied again. The lost history cannot be recovered, except from a backup |
| `37671f2ff250` historical round totals | `alembic downgrade 237f7fc627f8` | Drops the seven `hist_*` tables and every historical row. The seasons, players, roster memberships and source documents the historical load added stay. To recover: `alembic upgrade head`, then `python -m asa_golf.historical.load` (the records and decisions are in the repository) |
| `237f7fc627f8` team results | `alembic downgrade 8007b6d10455` | Drops the team-result tables and the added columns. To recover: upgrade, then re-ingest the saved Clippd pages |
| `8007b6d10455` initial schema | Never in production | Drops everything |

### Data loads

- **One historical event:** as the owner, after approval, run `DELETE FROM hist_event WHERE slug = '<event_id>';`. The delete cascades to its team rounds, player results and held entries. Running the loader again restores the event.
- **Historical review decisions:** edit `data/historical/review_decisions.json` and run the loader again. It updates rows in place, keyed by event, team listing order and player.
- **Clippd tournaments:** running the ingest for a tournament again replaces its rounds and updates its team results in place.
- **Everything:** use Neon's point-in-time restore (or a branch taken before the load). Verify the restored branch before making it the primary one.
- **After any manual change** (including the deletes above): run a loader once, so that the load history records the change and `data_version` moves. Otherwise clients keep the old version.

### Read-only role

Run as the owner. Then point the API back at its previous connection, which is allowed only while the API is local.

```sql
DROP OWNED BY asa_golf_api_readonly;  -- revokes its privileges in this database
DROP ROLE asa_golf_api_readonly;
```

### Authentication

- Switching `ASA_GOLF_AUTH_MODE` back to `local` is acceptable only while the local-only guard is in place.
- If the identity provider or its settings break in a shared deployment, take the API offline. Never disable authentication.
