# Runbook: Local Development

## Prerequisites

| Tool | Version | Why |
|---|---|---|
| uv | 0.12 or later | Python 3.12 environment and locked dependencies (the system Python is too old) |
| Node.js | 24.15 or later | The dashboard |
| PostgreSQL | 18 (optional) | Integration tests, backups and restores (`brew install postgresql@18`) |
| k6 | 2.x (optional) | Load tests (`brew install k6`) |

## Set up

```
git clone https://github.com/AnikMajumdar/ASAGolf.git && cd ASAGolf
uv sync --python 3.12
cp .env.example .env        # then fill in the values you were given; never commit .env
cd frontend && npm ci && cd ..
```

Without Neon credentials, build a local database from the repository's own sources and point the API at it:

```
uv run python scripts/build_e2e_db.py .e2e/asa.db
ASA_GOLF_API_DATABASE_URL=sqlite:///$PWD/.e2e/asa.db uv run python -m asa_golf.api
```

## Run

```
uv run --env-file .env python -m asa_golf.api              # API: http://127.0.0.1:8000, docs at /api/v1/docs
cd frontend && npm run dev                                 # dashboard: http://localhost:3000
```

- **Port taken:** if port 8000 is in use, start the API with `--port 8765` and the dashboard with `ASA_GOLF_API_URL=http://127.0.0.1:8765 npm run dev`.
- **Local mode:** the API answers this machine only, and treats every request as the local developer (`admin` and `analyst`).
- **Rate limits** apply locally too. If you script many requests, set `ASA_GOLF_RATE_LIMIT_ENABLED=false`.

### With Clerk sign-in, as deployed

Needs access to the Clerk application (`docs/security.md`). Put its development keys in `frontend/.env.local` (git-ignored) with `clerk env pull --app <ASA Golf app id> --file frontend/.env.local` (`clerk apps list` shows the id), then:

```
ISSUER=https://crucial-anteater-8018.clerk.accounts.dev
ASA_GOLF_AUTH_MODE=oidc ASA_GOLF_OIDC_ISSUER=$ISSUER ASA_GOLF_OIDC_AUDIENCE=asa-golf-api \
  ASA_GOLF_OIDC_JWKS_URL=$ISSUER/.well-known/jwks.json uv run --env-file .env python -m asa_golf.api
cd frontend && npm run build && ASA_GOLF_DASHBOARD_AUTH=clerk npm run start   # build and run with the same mode
```

Sign in with an account that has a role, or let the tests do it: `npm run e2e:auth` (`docs/testing.md`).

## Test

```
uv run ruff check . && uv run mypy && bash scripts/check_secrets.sh
uv run pytest -q                                           # PostgreSQL tests skip without a test database
ASA_GOLF_TEST_DATABASE_URL=postgresql+psycopg://postgres:<pw>@127.0.0.1:5432/asa_golf_test uv run pytest -q --cov
cd frontend && npm run lint && npm run typecheck && npm run test:coverage && npm run e2e
```

Details, including the end-to-end tests on PostgreSQL as CI runs them, are in `docs/testing.md`.

## Change the API contract

After changing routes or response models:
1. Run `uv run python scripts/export_openapi.py`, then `cd frontend && npm run gen:api`.
2. Commit the regenerated `frontend/src/lib/api/openapi.json` and `schema.d.ts`; CI fails if they drift.
3. Update `docs/api/api-contract.md`.
