# ASA Golf dashboard

The ASA Golf dashboard: **Overview**, **Players**, **Tournaments** and **Historical results** for UC Davis women's golf, on the real project data served by the API. Deployed at https://asa-golf-dashboard.vercel.app for the UC Davis Women's Golf club: anyone can register, and every account reads the data (`../docs/deployment.md`, `../docs/club-guide.md`).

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
- **No browser access to the API:** the dashboard's pages fetch the API on the server, so the browser never calls it. The API's network guard stays on, no CORS is needed, tokens never reach the browser, and the dashboard cannot bypass the API's authorization.
- **Timeout:** a page waits `ASA_GOLF_API_TIMEOUT_MS` (15 s) for the API, then shows "API unavailable".
- **No direct database access:** the dashboard never touches the database.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Development server |
| `npm run build` / `npm start` | Production build and server |
| `npm run lint` | ESLint (Next.js core web vitals and TypeScript rules) |
| `npm run typecheck` | Route types (`next typegen`), then `tsc --noEmit` |
| `npm test` | Vitest unit and component tests |
| `npm run test:coverage` | The same, with coverage (`src/lib` must stay at 80% of lines or more) |
| `npm run e2e` | Playwright end-to-end tests (see below) |
| `npm run e2e:auth` | Sign-in tests with real Clerk (needs the keys in `.env.local`; see below) |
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
| `src/app/(dashboard)/` | Routes with the dashboard shell: `/`, `/players`, `/players/[playerId]`, `/tournaments`, `/tournaments/[tournamentId]`, `/historical`, `/historical/[eventId]`. Each has a `loading.tsx` skeleton |
| `src/app/(auth)/` | `/sign-in` and `/sign-up`, without the shell |
| `src/proxy.ts` | Next.js proxy: in `clerk` mode, every page except sign-in and sign-up needs a signed-in user |
| `src/components/ui/` | Design-system primitives: card, stat, badge, table, states, page header |
| `src/components/charts/` | Recharts components (client components) |
| `src/components/shell/` | Navigation (only the sections `/me` allows), account and data status |
| `src/lib/api/` | Typed server-side API client (sends the access token; keeps `Retry-After`) |
| `src/lib/auth-mode.ts` | The sign-in mode and whether Clerk's keys are present (no Clerk import) |
| `src/lib/auth.ts` | The token seam: the one place that supplies the user's access token |
| `src/lib/access.ts` | Which sections a viewer's permissions open, and how to describe the viewer |
| `src/lib/` | Formatting, page loading, timeline helpers |
| `e2e/` | Playwright tests |

## Tests

- **Unit and component tests** (`npm test`) cover:
  - formatting (score to par, signs, dates);
  - the API client (URLs, error envelopes, an unreachable API, the bearer token, `Retry-After`);
  - the token seam and the access logic;
  - sign-in, no-access and rate-limit states;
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
  - **PostgreSQL, as in CI:** build the database with `scripts/build_e2e_db.py postgresql+psycopg://…/asa_golf_e2e`, create the read-only role, and set `E2E_DATABASE_URL` (`../docs/testing.md`).
  - **Another API:** set `E2E_API_URL` to test against an API that is already running, for example on the Neon data.
  - **Screenshots:** `SCREENSHOTS=1 E2E_API_URL=http://127.0.0.1:8765 npx playwright test screenshots` captures them into `../docs/screenshots/`.

## Sign-in (Clerk)

The dashboard's server sends the signed-in user's token to the API; the browser never calls the API.

| `ASA_GOLF_DASHBOARD_AUTH` | Behaviour |
|---|---|
| `none` (default) | No sign-in, no token: for local development against the API's local mode. Clerk is never loaded |
| `clerk` | `src/proxy.ts` sends anyone not signed in to `/sign-in`. Each page render asks Clerk once for the user's `asa-golf-api` template token and sends it to the API. Needs `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY`; without them every page says "sign-in is not configured" |

- **Same mode for build and run:** the layouts read the mode while prerendering, so set it for `npm run build` too (Vercel does).
- **Keys:** `clerk env pull --app <ASA Golf app id> --file .env.local` (`clerk apps list` shows the id) writes the development keys to the git-ignored `.env.local`. The secret key never goes in the repository, chat or CI logs.
- **Keyless mode:** Clerk is never started without keys (in development Clerk would otherwise create a temporary application through its servers, an external request the project has not approved).
- **Accounts and roles:** anyone can sign up, and every account reads the golf data as a `member` (the API's default role). Only `admin` is set in Clerk public metadata, which users cannot edit (`../docs/security.md`, "Clerk set-up").
- **Error states:** a deployed dashboard never shows commands or internal messages: "Your session has ended" (sign in again), "No access" (the account may not open that view), "API unavailable" (reload), with the API's request id as a reference.

### Sign-in tests

`npm run e2e:auth` (`playwright.auth.config.ts`, `e2e-auth/`) signs in through the real Clerk development instance with its test accounts (`+clerk_test` addresses, which receive no email):

```
npm run e2e:auth                                                     # local: API in oidc mode + a clerk-mode production build
E2E_BASE_URL=https://asa-golf-dashboard.vercel.app E2E_API_URL=https://asa-golf-api.vercel.app npm run e2e:auth   # the deployment
```

Locally the API reads `../.e2e/asa.db`, or `E2E_DATABASE_URL`. CI does not run this suite: it needs the network and the Clerk secret key.
