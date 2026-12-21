# ASA Golf: Architecture

```mermaid
flowchart LR
  subgraph Sources
    C[Saved Clippd pages<br/>data/raw/clippd]
    P[Official UC Davis PDFs<br/>data/raw/ucdavis]
  end
  subgraph Loaders["Loaders (database owner, by hand)"]
    I[asa_golf.ingest]
    H[asa_golf.historical.load]
  end
  DB[(Neon PostgreSQL<br/>hole-level tables, hist_* tables,<br/>data_load history)]
  API[FastAPI read-only API<br/>/api/v1, local only<br/>read-only role]
  WEB[Next.js dashboard<br/>Server Components<br/>frontend/]
  B[Browser on the same machine]
  C --> I --> DB
  P --> H --> DB
  DB --> API
  API -- "server-side fetch<br/>(JSON, typed from OpenAPI)" --> WEB
  WEB -- HTML/RSC --> B
```

- **Loaders:**
  - Each loader records every run in `data_load` (status; whether the data changed, by content fingerprint).
  - Hole-level and round-total data go to separate tables and never mix.
- **API** (`src/asa_golf/api`):
  - Read-only. It binds to 127.0.0.1 and refuses requests from other machines.
  - Authentication is `local` or `oidc` (Clerk).
  - Each request is one read-only, repeatable-read transaction through the read-only role.
  - `queries.py` is the only database code; `analytics/` is pure calculation.
- **Dashboard** (`frontend/`):
  - Next.js App Router with Cache Components.
  - Pages are Server Components that call the API from the server (`src/lib/api`), so the browser never talks to the API.
  - So the API's local-only guard and authorization stay in force, no CORS is needed, and no credential reaches the browser.
  - The API's TypeScript types are generated from its OpenAPI spec (`scripts/export_openapi.py`, then `npm run gen:api`). CI fails when they drift.
  - Each page streams behind a `loading.tsx` skeleton. The layout and navigation are a static shell.
- **Filters:** they live in the URL (`?season=2024-25&data=round_totals`), so every view is a shareable link and the API request always matches the page.
- **Caching:** none of API responses beyond one render (`React.cache` dedupes identical calls within a request). `data_version` makes a future cache safe once load history is live on Neon.

## Local development

```
uv run --env-file .env python -m asa_golf.api                 # API on http://127.0.0.1:8000
cd frontend && npm install && npm run dev                     # dashboard on http://localhost:3000
```

If port 8000 is taken, start the API with `--port 8765` and the dashboard with `ASA_GOLF_API_URL=http://127.0.0.1:8765 npm run dev`.

## Tests

| Layer | Command | What it covers |
|---|---|---|
| API unit and SQLite integration | `uv run pytest -q` | Routes, analytics, loaders, load history, privacy scans |
| PostgreSQL integration | `ASA_GOLF_TEST_DATABASE_URL=… uv run pytest -q -m postgres` | Migrations, read-only sessions, the read-only role with and without the `data_load` grant |
| Dashboard unit and component | `cd frontend && npm test` | Formatting, API client errors, estimates and intervals, coverage, filters |
| End-to-end | `uv run python scripts/build_e2e_db.py .e2e/asa.db && cd frontend && npm run e2e` | Real API and production build: navigation, filters, figures equal to the API's, data notes, held identities, no sideways scrolling at three sizes |
