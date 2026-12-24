# ASA Golf: Testing

Tests are part of every change: CI runs all of them on every push and pull request, and a failing check blocks the merge (`docs/contributing.md`).

## Layers

| Layer | Where | Runs on | What it proves |
|---|---|---|---|
| Unit: analytics | `tests/test_analytics_*.py` (synthetic data, `tests/synthetic_rounds.py`) | Python | Statistics, clustering, intervals only with enough clusters, segments, holes, team results |
| Unit: ingestion and validation | `tests/test_clippd_ingest.py`, `tests/test_historical.py`, `tests/test_rosters.py` | SQLite | Parsing, Pydantic validation, roster and alias rules, held identities, review decisions, idempotent loads, byte-identical regeneration of the historical records |
| Load history and data version | `tests/test_loads.py` | SQLite | Succeeded, partial, failed and interrupted loads; identical reloads are not changes; failures roll back; manual edits are detected; the history command |
| API: contract and data rules | `tests/test_api.py` | SQLite with the real 2025 pages and the 17 PDFs | Every route's figures; validation and unknown parameters (422); missing records (404); empty databases; paging; database failures (503) without leaking details; data-quality notes; no competitor or held name in any response |
| API: authentication | `tests/test_api_auth.py` | Test identity provider (local keys, no network) | Valid, expired, wrong issuer or audience, other key, HMAC, unsigned and incomplete tokens; key withdrawal; provider outage; fail-closed settings |
| API: authorization matrix | `tests/test_api_access.py` | Test identity provider | Every route as every role (admin, coach, analyst, athlete, no role) against the matrix in `docs/security.md`; no token, bad and expired tokens; athletes off and on; disguised player ids; parameter escalation; bounded token lifetime; `azp`; deny by default; `/me`; `/admin/runtime` |
| API: operations | `tests/test_api_operations.py` | Fake clock, SQLite | Rate limits (429, Retry-After, recovery, no bypass by parameters, per user and per address, trusted proxies); staging network rules; fail-closed configuration; probes; headers and request ids; 500 without details; pool exhaustion (503); one engine under concurrent start; logs without tokens |
| PostgreSQL integration | `tests/test_postgres.py` (marker `postgres`) | PostgreSQL 18.7 | Migrations up, check, down, up; constraints; read-only transactions; the documented read-only role (privileges, timeout, no writes); the Data API revocation; load history; one load at a time; time-zone-independent fingerprints |
| Dashboard: unit and component | `frontend/src/**/*.test.ts(x)` (Vitest) | jsdom | Formatting, estimates and intervals, the API client (tokens, errors, Retry-After), access logic, the auth seam, error states |
| End to end, full stack | `frontend/e2e/*.spec.ts` (Playwright) | Production build + real API + PostgreSQL through the read-only role | Navigation, filters in the URL, figures equal to the API's, data notes, held identities, not-found pages, the account panel, no sideways scrolling at three screen sizes |
| End to end, sign-in | `frontend/e2e-auth/*.spec.ts` (Playwright, `npm run e2e:auth`) | Real Clerk development instance; the API in `oidc` mode; locally (production build) or against the deployment (`E2E_BASE_URL`, `E2E_API_URL`) | Signed-out visitors are sent to sign-in; the API refuses requests without a valid token; a coach signs in, reads team, tournament and player pages, and signs out; an account without a role in Clerk reads the data as a `member`; a new visitor registers without an invitation and reads the data at once; sessions persist across reloads and tabs; a wrong password is refused; a forgotten password is reset by email code; a user cannot give herself a role beyond the API's default roles (from her own browser), and reaches admin routes only when `admin` is a default (`E2E_DEFAULT_ROLES`, `member` unless set; `member,admin` against production for now); an expired token is refused; an administrator (a temporary account) keeps admin access; no secret key, API token, database URL or API address reaches the browser. Temporary accounts are deleted, and leftovers removed at the next run |
| Load | `scripts/load/api-load.js` (k6) | Local controlled environment only | Latency percentiles, throughput, pool use, rate-limit enforcement, database outage and recovery (`docs/performance.md`) |

## Running them

```
uv run pytest -q                                                    # everything except PostgreSQL (skipped)
ASA_GOLF_TEST_DATABASE_URL=postgresql+psycopg://postgres:<pw>@127.0.0.1:5432/asa_golf_test \
  uv run pytest -q --cov                                            # everything, with coverage, as CI does
cd frontend && npm run test:coverage                                # dashboard unit tests
cd frontend && npm run e2e                                          # end to end on a SQLite copy (builds first)
cd frontend && npm run e2e:auth                                     # sign-in, with the Clerk keys in frontend/.env.local
```

The sign-in suite needs the network and the Clerk development keys, so CI does not run it (it would need the Clerk secret key as a repository secret). Run it before every release, locally and against the deployment (`docs/deployment.md`, "Deploying").

As CI runs the end-to-end tests (PostgreSQL, the read-only role):

```
uv run python scripts/build_e2e_db.py postgresql+psycopg://postgres:<pw>@127.0.0.1:5432/asa_golf_e2e
uv run python - <<'PY'                       # the read-only role, from docs/security.md
import sys; sys.path.insert(0, "tests")
from role_sql import statements
from sqlalchemy import create_engine, text
with create_engine("postgresql+psycopg://postgres:<pw>@127.0.0.1:5432/asa_golf_e2e").begin() as c:
    for s in statements("asa_golf_e2e", "e2e-only-password"): c.execute(text(s))
PY
cd frontend && E2E_DATABASE_URL=postgresql+psycopg://asa_golf_api_readonly:e2e-only-password@127.0.0.1:5432/asa_golf_e2e npm run e2e
```

- **Test databases:** the PostgreSQL tests need a disposable database whose name contains `test`. They drop and recreate its `public` schema, and refuse Neon hosts. **Never point a test at Neon.**
- **Rate limits** are off in the test suite (`tests/conftest.py`) except in the tests that enable them explicitly, and off in the end-to-end tests (one local identity, many parallel requests).

## Coverage

- **Backend:** at least 90% overall and at least 90% for the critical modules (analytics, API, loads, queries, data quality). It was 95% overall on 2026-12-22, with the critical modules at 97 to 100%.
  - **Excluded:** `asa_golf/api/__main__.py`, which only starts uvicorn and is exercised by the end-to-end tests.
- **Dashboard:** `frontend/src/lib` at least 80% of lines (96% now). Pages and charts are Server Components that fetch data; the end-to-end tests cover them, not unit coverage.
- **Rule:** coverage gates are a floor, not a goal. Add tests for behaviour; never add tests just to raise a number.

## Writing tests

- **Deterministic:** no network (the test identity provider signs tokens locally), fake clocks for time, no sleeping.
- **Real data where it matters:** the API tests load the committed Clippd pages and official PDFs. Synthetic data appear only in analytics unit tests, clearly labelled.
- **No production data or credentials in CI:** CI builds its databases from the repository's sources.
- **Bug fixes:** add a test that fails without the fix (as for the engine race and the time-zone fingerprint).
