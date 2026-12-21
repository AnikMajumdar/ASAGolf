# ASA Golf dashboard

The first ASA Golf dashboard: **Overview**, **Players**, **Tournaments** and **Historical results** for UC Davis women's golf, on the real project data served by the local API.

- **Stack:** Next.js 16 (App Router, Cache Components), TypeScript, Tailwind CSS v4 and Recharts.
- **Design system:** `../docs/design-system.md`.
- **Architecture:** `../docs/architecture.md`.
- **Screenshots:** `../docs/screenshots/`.

## Run it locally

Requirements: Node.js 24.15 or later, and the API running on the same machine.

```
# 1. The API (repository root), reading Neon through the read-only role from .env:
uv run --env-file .env python -m asa_golf.api            # http://127.0.0.1:8000

# 2. The dashboard:
cd frontend
npm install
npm run dev                                              # http://localhost:3000
```

- **API address:** set `ASA_GOLF_API_URL` (see `.env.example`) when the API is not on `http://127.0.0.1:8000`, for example `ASA_GOLF_API_URL=http://127.0.0.1:8765 npm run dev`.
- **Server only:** the variable is read by the server only and is never sent to the browser.
- **No browser access to the API:** the dashboard's pages fetch the API on the server, so the browser never calls it. Its local-only guard therefore stays on, no CORS is needed, and the dashboard cannot bypass the API's authorization.
- **No direct database access:** the dashboard never touches the database.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Development server |
| `npm run build` / `npm start` | Production build and server |
| `npm run lint` | ESLint (Next.js core web vitals and TypeScript rules) |
| `npm run typecheck` | Route types (`next typegen`), then `tsc --noEmit` |
| `npm test` | Vitest unit and component tests |
| `npm run e2e` | Playwright end-to-end tests (see below) |
| `npm run gen:api` | Regenerates `src/lib/api/schema.d.ts` from `src/lib/api/openapi.json` |

## API types

`src/lib/api/openapi.json` is the API's OpenAPI spec. `schema.d.ts` is generated from it, and `src/lib/api/index.ts` wraps every endpoint with those types. After changing the API:

```
uv run python scripts/export_openapi.py      # from the repository root
cd frontend && npm run gen:api
```

CI regenerates both and fails if they differ from the committed files.

## Structure

| Path | Contents |
|---|---|
| `src/app/` | Routes: `/`, `/players`, `/players/[playerId]`, `/tournaments`, `/tournaments/[tournamentId]`, `/historical`, `/historical/[eventId]`. Each has a `loading.tsx` skeleton |
| `src/components/ui/` | Design-system primitives: card, stat, badge, table, states, page header |
| `src/components/charts/` | Recharts components (client components) |
| `src/components/shell/` | Navigation and data status |
| `src/lib/api/` | Typed server-side API client |
| `src/lib/` | Formatting, page loading, timeline helpers |
| `e2e/` | Playwright tests |

## Tests

- **Unit and component tests** (`npm test`) cover:
  - formatting (score to par, signs, dates);
  - the API client (URLs, error envelopes, an unreachable API);
  - when an interval may be shown;
  - coverage gaps;
  - the URL filters.
- **End-to-end tests** run the real API and a production build:

  ```
  uv run python scripts/build_e2e_db.py .e2e/asa.db   # from the repository root: SQLite from the repository's sources
  cd frontend && npx playwright install chromium && npm run e2e
  ```

  - **What they check:**
    - navigation;
    - season and data filters;
    - figures equal to the API's responses;
    - the Royal Ka'anapali yardage note;
    - Gunrock 2022's printed 866 against its 865 in rounds;
    - held identities never shown as players;
    - not-found pages;
    - no sideways scrolling at phone, tablet and desktop sizes.
  - **Another API:** set `E2E_API_URL` to test against an API that is already running, for example on the Neon data.
  - **Screenshots:** `SCREENSHOTS=1 E2E_API_URL=http://127.0.0.1:8765 npx playwright test screenshots` captures them into `../docs/screenshots/`.
