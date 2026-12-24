# ASA Golf

Performance analytics for **UC Davis Women's Golf**. ASA Golf loads official tournament results, computes team and player analytics with honest uncertainty, and shows them to the club's members in a sign-in-protected dashboard.

- **Dashboard:** https://asa-golf-dashboard.vercel.app (anyone can create an account; every account reads the golf data)
- **API:** https://asa-golf-api.vercel.app/api/v1 (needs a token; there is nothing public to browse)
- **Status:** in operation for the UC Davis Women's Golf club (`docs/sprint-8-operational-deployment.md`). Members: `docs/club-guide.md`; administrators: `docs/administrator-guide.md`

## Contents

1. [Project overview](#1-project-overview)
2. [Objectives](#2-objectives)
3. [Features](#3-features)
4. [Technology stack](#4-technology-stack)
5. [Architecture](#5-architecture)
6. [Repository structure](#6-repository-structure)
7. [Local development](#7-local-development)
8. [Installation](#8-installation)
9. [Environment variables](#9-environment-variables)
10. [Database and migrations](#10-database-and-migrations)
11. [Testing](#11-testing)
12. [API](#12-api)
13. [Deployment](#13-deployment)
14. [Contributing](#14-contributing)

## 1. Project overview

The UC Davis women's golf team plays college tournaments in which each school's players post round scores, and the team's score is built from its best rounds. Results are published by the host schools and by UC Davis Athletics. ASA Golf turns those results into a dataset and a dashboard that answers coaches' questions: how did the team finish against the field, how did each player score, which holes and rounds went well, and how does this season compare with earlier ones.

Rules that shape everything in this repository:

- **Scope:** UC Davis women's golf only, and only courses the team actually played.
- **Identity:** the official UC Davis roster decides who is a player. A result whose identity cannot be confirmed is held, never guessed.
- **Competitors:** other schools appear only as teams, never as individual players.
- **No invented data:** nothing is fabricated, estimated or filled in. Missing seasons are shown as missing; discrepancies between sources are recorded, never silently corrected.
- **Provenance:** every loaded value traces to a committed source document (`data/`), and every load is recorded.

## 2. Objectives

- Give coaches a trustworthy, current view of team and player performance.
- Keep every figure traceable to an official source, with its sample size and uncertainty.
- Open to every club member who registers, but never public: sign-in on every page, no search indexing, administrative functions only for administrators.
- Run within free tiers, with documented procedures that someone new to the project can follow.

## 3. Features

- **Team overview:** events, finish percentile, strokes versus the field per round, best finish and top-three finishes; a timeline across seasons; season cards; recent results; data coverage and freshness.
- **Tournaments:** every UC Davis team result, filterable by season and by data type. Hole-by-hole events show the field (teams only), round-by-round team scores against the field, and each UC Davis player's rounds.
- **Historical results:** the 2021-22 and 2022-23 official result PDFs (round totals), with data-quality notes.
- **Players:** scoring average, score to par and trends per player, in both datasets.
- **Analytics with uncertainty:** every statistic carries its sample size and a status. Intervals appear only when there is enough data (`docs/analytics.md`).
- **Access control:** open registration with Clerk. Every signed-in account is a `member` and reads all the golf data; `admin` adds the operational routes (for now every account has it, by the project manager's decision); the API denies by default and users cannot change their own roles.
- **Data in the database (2026-12-24):** 17 events from 2021-22 and 2022-23 (round totals) and 2 events from 2024-25 (hole by hole). 2023-24, 2025-26 and 2026-27 have no data yet: no approved source has their results (`docs/historical-seasons-2023-27.md`).
- **Operations:** daily encrypted backups that prove their own restore, and an uptime monitor, both on GitHub Actions (`docs/runbooks/backup-and-restore.md`, `docs/operations.md`).

## 4. Technology stack

| Layer | Technology |
|---|---|
| API | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2.1, psycopg 3, PyJWT, uvicorn |
| Data | PostgreSQL 18 on Neon; Alembic migrations; SQLite for local and test copies |
| Dashboard | Next.js 16 (App Router, Cache Components), React 19, TypeScript, Tailwind CSS 4, Recharts |
| Sign-in | Clerk (`@clerk/nextjs` in the dashboard; the API checks Clerk's tokens against its published keys) |
| Hosting | Vercel (two projects: dashboard and API), Neon, Clerk |
| Tooling | uv, npm, Ruff, mypy, ESLint, Vitest, Playwright, pytest, k6, gitleaks, GitHub Actions |

## 5. Architecture

```mermaid
flowchart LR
  subgraph Sources["Official sources, committed in data/"]
    S1["UC Davis result PDFs"]
    S2["Saved Clippd pages"]
    S3["Official rosters"]
  end
  L["Loaders<br/>(database owner, by hand)"]
  DB[("Neon PostgreSQL")]
  API["FastAPI API<br/>read-only · /api/v1"]
  WEB["Next.js dashboard<br/>(server-side calls only)"]
  CK["Clerk<br/>(sign-in)"]
  U["Club member's browser"]
  S1 --> L
  S2 --> L
  S3 --> L
  L -- "owner role" --> DB
  DB -- "read-only role" --> API
  API -- "JSON, server to server" --> WEB
  WEB -- "pages" --> U
  U -. "sign in" .-> CK
  CK -. "token for the API" .-> WEB
  CK -. "public keys" .-> API
```

- **Loaders** parse the committed sources, validate them against the roster and record every load. Only the database owner runs them.
- **The API** only reads, through a database role that cannot write. It checks every request's token and role, rate-limits, and returns analytics with sample sizes.
- **The dashboard** calls the API from its server with the signed-in user's token. The browser never talks to the API or the database, and never sees an API token.

More views (authentication, entities, ingestion, deployment) are in `docs/architecture.md`.

## 6. Repository structure

| Path | Contents |
|---|---|
| `src/asa_golf/api/` | The API: app, settings, authentication, authorization, rate limits, routes |
| `src/asa_golf/analytics/` | Pure statistics, with no database or web code |
| `src/asa_golf/queries.py` | Every database read used by the analytics |
| `src/asa_golf/ingest.py`, `historical/`, `loads.py` | Loaders, validation and the load history |
| `api/index.py` | The API's entrypoint on Vercel |
| `alembic/` | Database migrations |
| `frontend/` | The dashboard (`frontend/README.md`) |
| `data/` | Committed sources: rosters, saved pages, official PDFs, review decisions |
| `scripts/` | OpenAPI export, test-database builder, backups, season inventory, benchmark, load test, secret check |
| `.github/workflows/` | CI on every push and pull request; the daily database backup; the uptime monitor |
| `tests/` | Backend tests: unit, API, authorization, operations, PostgreSQL |
| `docs/` | Documentation; start at `docs/index.md` |

## 7. Local development

You can run the whole system on a laptop without any credentials, using a database built from the repository's own sources.

```
uv run python scripts/build_e2e_db.py .e2e/asa.db                          # build the local database (SQLite)
ASA_GOLF_API_DATABASE_URL=sqlite:///$PWD/.e2e/asa.db uv run python -m asa_golf.api   # API on http://127.0.0.1:8000
cd frontend && npm run dev                                                 # dashboard on http://localhost:3000
```

- **Local mode:** the API answers requests from this machine only and treats you as the local developer, and the dashboard needs no sign-in (`ASA_GOLF_DASHBOARD_AUTH=none`).
- **With the project's Neon database:** put the connection strings you were given in `.env` (section 9) and start the API with `uv run --env-file .env python -m asa_golf.api`.
- **With sign-in as deployed:** `docs/runbooks/local-development.md`, "With Clerk sign-in, as deployed".
- **API documentation** is served locally at http://127.0.0.1:8000/api/v1/docs.

## 8. Installation

Prerequisites:

| Tool | Version | Needed for |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | 0.12 or later | Python 3.12 and the locked dependencies |
| Node.js | 24.15 or later | The dashboard |
| PostgreSQL | 18 (optional) | Integration tests, backups and restores |
| k6 | 2.x (optional) | Load tests |

```
git clone https://github.com/AnikMajumdar/ASAGolf.git && cd ASAGolf
uv sync                                   # Python 3.12 (from .python-version) and the locked dependencies
cd frontend && npm ci && cd ..            # the dashboard's locked dependencies
cp .env.example .env                      # optional: only if you have database access
cp frontend/.env.example frontend/.env.local
```

## 9. Environment variables

Configuration comes only from environment variables. Copy the templates and fill in what you need; **never commit real values**. `.env` and `frontend/.env.local` are git-ignored.

| File | Read by | Main variables |
|---|---|---|
| `.env` (from `.env.example`) | The API, migrations, loaders, backups: `uv run --env-file .env …` | `DATABASE_URL` (database owner; migrations and loaders only), `ASA_GOLF_API_DATABASE_URL` (the API's read-only role) |
| `frontend/.env.local` (from `frontend/.env.example`) | The dashboard (Next.js loads it) | `ASA_GOLF_API_URL`, `ASA_GOLF_DASHBOARD_AUTH` (`none` or `clerk`), `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` |

- **Secrets:** the database URLs and `CLERK_SECRET_KEY`. Ask the project manager for access; they are never shared in the repository, chat or CI logs. Deployed values live in Vercel's encrypted variables.
- **`source .env` does not work:** the database URLs contain `&`. Use `uv run --env-file .env …`.
- **Every variable**, its default and its meaning: `docs/operations.md`.

## 10. Database and migrations

- **Schema:** Alembic migrations in `alembic/versions/`; the production database is at the latest revision (`c364d60a1537`). Tables and identity rules: `docs/data-dictionary.md`.
- **Two roles:** the database owner (`DATABASE_URL`) runs migrations and loaders; the API uses a separate read-only role (`ASA_GOLF_API_DATABASE_URL`) that cannot write (`docs/security.md`).
- **A new local database with all the committed data:** `scripts/build_e2e_db.py` applies the real migrations (PostgreSQL) or creates the tables (SQLite), then runs the recorded loaders over the saved Clippd pages and the 17 official PDFs:

  ```
  createdb asa_golf_dev                                                                  # PostgreSQL, a disposable database
  uv run python scripts/build_e2e_db.py postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/asa_golf_dev
  ```

- **Applying migrations** to a database you own: `DATABASE_URL=<owner URL> uv run alembic upgrade head` (Alembic reads `DATABASE_URL`).
- **Changing the production database:** only through the runbooks, with a verified backup first and the project manager's approval: `docs/runbooks/database-migrations.md`, `docs/runbooks/data-ingestion.md`, `docs/runbooks/backup-and-restore.md`.

## 11. Testing

```
uv run ruff check . && uv run mypy && bash scripts/check_secrets.sh      # lint, types, secret check
uv run pytest -q                                                         # backend (PostgreSQL tests skip without a test database)
cd frontend && npm run lint && npm run typecheck && npm run test:coverage   # dashboard lint, types, unit tests
cd frontend && npm run e2e                                               # end to end: production build + real API (builds first)
cd frontend && npm run e2e:auth                                          # sign-in, registration and access with real Clerk (needs the Clerk keys)
```

- **PostgreSQL tests:** set `ASA_GOLF_TEST_DATABASE_URL` to a disposable local database whose name contains `test` (never Neon).
- **CI** (GitHub Actions) runs on every push and pull request: secret and dependency scans, migration checks, backend tests with coverage on PostgreSQL 18.7, and the dashboard's checks and end-to-end tests on PostgreSQL through the read-only role. "All required checks" must pass before a merge.
- **Details:** `docs/testing.md`.

## 12. API

- **Base path:** `/api/v1`, read-only (`GET` only), JSON. Data routes answer an envelope `{"data": …, "meta": …}` with the data version and filters.
- **Routes:** seasons, tournaments (team results, scorecards, holes, segments), team (results, timeline, scoring, segments), players (summary, trends, scoring), historical events and players, plus `/me`, `/dataset`, `/health` and the probes `/livez` and `/readyz`.
- **Authentication:** `Authorization: Bearer <token>` with a Clerk token from the `asa-golf-api` template; locally, no token (local mode). Each route needs a permission that the caller's roles grant (in production every signed-in account is a `member`); the full matrix is in `docs/security.md`.
- **Errors:** `{"error": {"code", "message", "request_id"}}`; `401`, `403`, `404`, `422`, `429` (with `Retry-After`) and `503`.
- **Reference:** `docs/api/api-contract.md` (v1.4), the interactive docs at `/api/v1/docs` when running locally, and the OpenAPI document in `frontend/src/lib/api/openapi.json`. Analytics methods: `docs/analytics.md`.

## 13. Deployment

The dashboard and the API run as two Vercel projects (`asa-golf-dashboard` from `frontend/`, `asa-golf-api` from the repository root), with Neon and Clerk. Releases are deployed from `main` with the Vercel CLI: a preview first, then promotion to production after checks.

```
npx vercel deploy --yes                          # API preview, from the repository root
(cd frontend && npx vercel deploy --yes)         # dashboard preview
```

The step-by-step procedure (configuration, checks, promotion, rollback, accounts and administrators) is in `docs/deployment.md`; the hosting decision is `docs/decisions/ADR-003-hosting.md`.

- **Operating it:** monitoring, logs and quotas in `docs/operations.md`; backups in `docs/runbooks/backup-and-restore.md`; outages and incidents in `docs/runbooks/incident-response.md`.
- **Costs:** $0 a month on the free plans of Vercel (Hobby), Neon, Clerk and GitHub; their limits are in `docs/sprint-8-operational-deployment.md`.

## 14. Contributing

- **Branches and commits:** branch from `main` (`feat/…`, `fix/…`, `docs/…`); Conventional Commits.
- **Pull requests:** explain what changed, why and how it was tested; every change reaches `main` through a reviewed pull request with "All required checks" passing, merged with a merge commit. Never force-push or rewrite shared history.
- **Approval first:** changes to data interpretation, access, hosting or costs go to the project manager.
- **Tests:** add tests for new behaviour; coverage gates are a floor, not a goal.
- **Secrets:** never commit them; CI scans every commit.

Full guidelines: `docs/contributing.md`. Documentation index: `docs/index.md`.
