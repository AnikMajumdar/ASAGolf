# ASA Golf

Performance analytics for the UC Davis Women's Golf team. The project loads tournament results into
PostgreSQL (Neon) and runs an analytics engine over them, with a read-only command-line report.

## Scope and data rules

- Only UC Davis women's golf players, events and the courses the team played.
- Competitor data is stored at team/tournament level only. No competitor player rows are stored or analysed.
- No fabricated or imputed data. Synthetic data appears only in unit tests and is clearly labelled.
- Official UC Davis sources (ucdavisaggies.com) are the authority for roster identity.
- Clippd: automated collection is paused until Clippd grants Partner API access or written permission
  (ToS §10.3). Ingestion only parses saved files.

Details: [docs/data-sources.md](docs/data-sources.md).

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- PostgreSQL: Neon in production. Any disposable PostgreSQL 16 or later for the integration tests.

## Setup

```
uv sync --python 3.12
cp .env.example .env    # then set DATABASE_URL in .env
```

| Variable | Used by | Notes |
|---|---|---|
| `DATABASE_URL` | Alembic, ingest, report | `postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require`. Keep it only in `.env`, which is git-ignored. Never commit or print it. |
| `ASA_GOLF_API_DATABASE_URL` | Local API | The API's read-only Neon role, created 2026-12-20 (see [docs/api-security.md](docs/api-security.md)). Keep it only in `.env`. Without it the API falls back to `DATABASE_URL`. |
| `ASA_GOLF_AUTH_MODE` | Local API | `local` (default; no credentials, this machine only) or `oidc` (bearer tokens from Clerk; also set `ASA_GOLF_OIDC_ISSUER`, `ASA_GOLF_OIDC_AUDIENCE`, `ASA_GOLF_OIDC_JWKS_URL`). See [docs/api-security.md](docs/api-security.md). |
| `ASA_GOLF_TEST_DATABASE_URL` | PostgreSQL integration tests | A disposable database whose name contains `test`. The tests drop and recreate its `public` schema, so never point it at Neon. |

Load `.env` with `uv run --env-file .env …`. The Neon URL contains `&`, so `source .env` does not work.

## Database migrations

The SQLAlchemy models in `src/asa_golf/models.py` are the source of truth, and `alembic/versions/` holds
the migrations:

| Revision | Description | Neon |
|---|---|---|
| `8007b6d10455` | Initial schema | Applied |
| `237f7fc627f8` | Team results and round details (additive) | Applied 2026-12-18 |
| `37671f2ff250` | Historical round totals: seven `hist_*` tables (additive) | Applied 2026-12-18 |

Neon was checked on 2026-12-18 after the last migration: `alembic current` is `37671f2ff250 (head)` and
`alembic check` finds no difference between the models and the database.

```
uv run --env-file .env alembic current       # read-only: the applied revision
uv run --env-file .env alembic check         # read-only: fails if the models and the database differ
uv run --env-file .env alembic upgrade head  # writes: production migrations need approval and a backup first
```

CI applies every migration to an empty PostgreSQL 18.7 database (Neon's version), runs `alembic check`,
downgrades to an empty database and upgrades again.

## Loading data

```
uv run --env-file .env python -m asa_golf.ingest --roster data/roster/ucdavis_womens_golf_2024-25.json \
    data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
```

Ingest runs in one transaction and is idempotent: re-running a tournament replaces its rounds and updates its
team results in place. `--backfill` fills columns added after a tournament was loaded without deleting rows.

Historical round totals (2021-22 and 2022-23, from the official UC Davis result PDFs) are a separate dataset
that never enters the hole-level tables ([docs/historical-round-totals.md](docs/historical-round-totals.md)):

```
uv run python -m asa_golf.historical.pdf_records                      # regenerate the parsed records from the PDFs
uv run --env-file .env python -m asa_golf.historical.load --dry-run   # validate and load, then roll back
uv run --env-file .env python -m asa_golf.historical.load             # load validated and reviewed records
```

A record loads only if it is validated or every review reason has a decision in
`data/historical/review_decisions.json`.

Both loaders record every run except a dry run in the `data_load` table: its status (`succeeded`, `partial`,
`failed`) and whether it changed the data. An identical reload is recorded as unchanged. They need the database
at the latest migration (`alembic upgrade head`) and stop with a clear message otherwise. The API's
`data_version` comes from this history; see [docs/api-proposal.md](docs/api-proposal.md).

## Analytics report

```
uv run --env-file .env python -m asa_golf.report --season 2024-25 [--player "Vani Karimanal"] [--format json --output report.json]
```

On PostgreSQL the report runs in a read-only transaction. Metric definitions, statistical methods and
limitations (for example, intervals need at least three independent clusters) are in
[docs/analytics.md](docs/analytics.md).

## Local API

```
uv run --env-file .env python -m asa_golf.api    # http://127.0.0.1:8000, documentation at /api/v1/docs
```

The API is for local development only. It is not deployed, and it must not be exposed until the checklist in
[docs/deployment.md](docs/deployment.md) is complete, including the read-only database role and authentication:

- Only `GET` routes. On PostgreSQL every request runs in a read-only transaction.
- The server binds to `127.0.0.1`. The app also refuses (403 `local_only`) any request whose client address
  is not this machine or whose `Host` header is not `127.0.0.1` or `localhost`, even if it is started on
  another interface. This guard applies in every authentication mode.
- Authentication: `local` mode (default) needs no credentials. `oidc` mode needs a bearer token from the
  identity provider with the `coach` or `analyst` role ([docs/api-security.md](docs/api-security.md)).
- Database errors return a generic 503 without connection details.
- Hole-level data and the 2021-23 round totals are served separately: the round totals only under
  `/api/v1/historical`.

## Dashboard

```
cd frontend && npm install && npm run dev    # http://localhost:3000, with the API running on this machine
```

The dashboard ([frontend/README.md](frontend/README.md)) has the Overview, Players, Tournaments and Historical results. It fetches the API on the server, so the browser never calls the API, and it never reads the database. Set `ASA_GOLF_API_URL` if the API is not on `http://127.0.0.1:8000`. Design: [docs/design-system.md](docs/design-system.md); architecture: [docs/architecture.md](docs/architecture.md); screenshots: [docs/screenshots/](docs/screenshots/).

The API contract (v1.2: endpoints, fields, paging and errors) is in [docs/api-proposal.md](docs/api-proposal.md).
Measured latencies are in [docs/performance.md](docs/performance.md); rerun them with
`uv run --env-file .env python scripts/bench_api.py /tmp/bench.json`.

## Tests and checks

```
uv run pytest -q                 # unit and SQLite integration tests; PostgreSQL tests are skipped
uv run ruff check .              # lint
uv run mypy                      # type check
bash scripts/check_secrets.sh    # fails if credentials are committed
```

SQLite tests do not prove PostgreSQL compatibility. The integration tests in `tests/test_postgres.py` apply
the migrations, check them against the models, ingest the saved 2025 events and the historical records twice,
check constraints, the read-only transactions of the report and the API, and the historical routes, and run the
documented read-only role SQL. Run them against a throwaway database:

```
createdb asa_golf_test   # or: docker run --rm -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=asa_golf_test -p 5432:5432 postgres:18.7
ASA_GOLF_TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/asa_golf_test uv run pytest -q -m postgres
```

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs on every pull request and on
pushes to `main`: the secret scan, ruff, mypy and pytest, then the migrations and integration tests on a
PostgreSQL 18.7 service container.

## Repository layout

| Path | Contents |
|---|---|
| `src/asa_golf/clippd.py` | Parser for saved Clippd tournament pages |
| `src/asa_golf/schemas.py` | Pydantic validation of parsed data |
| `src/asa_golf/models.py` | SQLAlchemy models |
| `src/asa_golf/ingest.py` | Roster matching and idempotent ingest (CLI) |
| `src/asa_golf/loads.py` | Load history: records every loader run and fingerprints the stored data |
| `src/asa_golf/data_quality.py` | Documented, unresolved data-quality notes that the API reports |
| `src/asa_golf/analytics/` | Pure analytics engine (no database imports) |
| `src/asa_golf/queries.py` | The only analytics code that reads the database |
| `src/asa_golf/report.py` | Read-only analytics report (CLI) |
| `src/asa_golf/api/` | Local read-only FastAPI app |
| `src/asa_golf/historical/` | Parser for the official 2021-23 result PDFs and the `hist_*` loader |
| `frontend/` | The dashboard (Next.js, TypeScript, Tailwind CSS, Recharts) and its tests |
| `scripts/` | Secret scan, API benchmark, OpenAPI export for the dashboard's types, end-to-end database builder |
| `alembic/` | Migrations |
| `data/raw/clippd/` | Saved source pages for the loaded events |
| `data/raw/ucdavis/` | Official UC Davis result PDFs, schedule pages, download log and recap classification |
| `data/historical/` | Parsed round-total records (generated) and the review decisions |
| `data/roster/` | Official UC Davis rosters (2021-22 to 2026-27) and the alias registry `aliases.json` |
| `docs/` | Data sources, analytics, API contract, security, deployment and rollback, validation, dashboard requirements, historical data, Clippd access and project summary |
| `tests/` | Unit, SQLite integration and PostgreSQL integration tests |

## Working rules

- Never commit `.env` or credentials. CI's secret scan fails the build if it finds them.
- Production database changes (migrations, data loads, roles) need project manager approval and a backup.
- Commits follow Conventional Commits (`feat(scope): …`, `fix: …`, `docs: …`).
- Pull requests may be stacked: a branch built on another open branch targets that branch, not `main`, and
  is retargeted after the base merges. Shared branches are never force-pushed without approval.
