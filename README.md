# ASA Golf

Performance analytics for **UC Davis Women's Golf**: a data pipeline from official sources, a read-only analytics API, and a coaching dashboard.

- **Scope:** UC Davis players and events only. Other schools appear only as teams.
- **No invented data:** nothing is fabricated or inferred, and gaps are shown as gaps.
- **Restricted:** access is for authorized staff. The project is not publicly deployed (`docs/deployment.md`).

## What it does

- **Loads official data** with full provenance and a load history:
  - hole-by-hole rounds (two 2024-25 events, from saved Clippd pages);
  - round totals for 2021-22 and 2022-23 (17 official UC Davis result PDFs).
- **Computes analytics** with sample sizes and honest uncertainty: team results against the field, player scoring, par types, round segments, hole difficulty, and a team timeline across both datasets.
- **Serves them** through a FastAPI API: read-only and versioned (`/api/v1`).
  - Access: authentication (Clerk tokens) and per-route authorization, deny by default.
  - Limits: rate limits per user and per address.
- **Shows them** in a Next.js dashboard: Overview, Players, Tournaments and Historical results.

## Technology

Python 3.12 · FastAPI · Pydantic · SQLAlchemy 2 · Alembic · PostgreSQL 18 (Neon) · PyJWT · uv · Next.js 16 · TypeScript · Tailwind CSS 4 · Recharts · Vitest · Playwright · k6 · GitHub Actions

## Repository

| Path | Contents |
|---|---|
| `src/asa_golf/api/` | The API: app, settings, authentication, authorization, rate limits, routes |
| `src/asa_golf/analytics/` | Pure statistics (no database or web code) |
| `src/asa_golf/queries.py` | Every database read for analytics |
| `src/asa_golf/ingest.py`, `historical/`, `loads.py` | Loaders, validation, load history |
| `alembic/` | Database migrations |
| `frontend/` | The dashboard (`frontend/README.md`) |
| `data/` | Committed sources: rosters, saved pages, official PDFs, review decisions |
| `scripts/` | OpenAPI export, test-database builder, backups, benchmark, load test |
| `tests/` | Backend tests (unit, API, authorization, PostgreSQL) |
| `docs/` | Documentation (`docs/index.md`) |

## Quick start

Prerequisites:
- [uv](https://docs.astral.sh/uv/) and Node.js 24.15 or later.
- Optional: PostgreSQL 18, for integration tests and backups.

```
uv sync --python 3.12
cd frontend && npm ci && cd ..
```

**Without credentials:** build a local database from the repository's own sources, then run the API on it and the dashboard:

```
uv run python scripts/build_e2e_db.py .e2e/asa.db
ASA_GOLF_API_DATABASE_URL=sqlite:///$PWD/.e2e/asa.db uv run python -m asa_golf.api   # http://127.0.0.1:8000/api/v1/docs
cd frontend && npm run dev                                                          # http://localhost:3000
```

**With access to the project's Neon database:** copy `.env.example` to `.env` (git-ignored), fill in the connection strings you were given, and run `uv run --env-file .env python -m asa_golf.api`.

Locally the API answers only requests from the same machine and treats you as the local developer. Every setting is in `docs/operations.md`.

## Tests

```
uv run ruff check . && uv run mypy && bash scripts/check_secrets.sh
uv run pytest -q                       # PostgreSQL tests run when ASA_GOLF_TEST_DATABASE_URL names a test database
cd frontend && npm run lint && npm run typecheck && npm run test:coverage && npm run e2e
```

CI runs all of this on every push, plus secret and dependency scans, migration checks and full-stack end-to-end tests on PostgreSQL 18.7 (`docs/testing.md`).

## Database

- **Schema:** Alembic migrations in `alembic/versions/` (Neon is at the latest, `c364d60a1537`).
- **Credentials:** the database owner runs migrations and loaders (`DATABASE_URL`); the API uses a separate read-only role (`ASA_GOLF_API_DATABASE_URL`).
- **Procedures:** `docs/runbooks/database-migrations.md`, `data-ingestion.md` and `backup-and-restore.md`.

## Documentation

Start at **`docs/index.md`**. The most used:
- [Architecture](docs/architecture.md) and [Data dictionary](docs/data-dictionary.md)
- [API contract](docs/api/api-contract.md) and [Analytics methodology](docs/analytics.md)
- [Security](docs/security.md), [Operations](docs/operations.md) and [Deployment](docs/deployment.md)
- [Testing](docs/testing.md), [Contributing](docs/contributing.md), [Runbooks](docs/runbooks/), [Decisions](docs/decisions/)
- [Sprint 6 audit](docs/sprint-6-audit.md): the current state, findings and open decisions

## Rules that do not change

- **Scope:** UC Davis women's golf only; only courses the team played.
- **Identity:** the official roster is the identity authority; unresolved identities stay held.
- **Competitors:** competitor data are team-level only.
- **No invented data:** no fabricated results or assumed values. Discrepancies are recorded, never corrected silently.
- **Clippd:** collection stays paused until Clippd grants written permission or API access (`docs/clippd-access.md`).
