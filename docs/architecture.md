# ASA Golf: Architecture

Six views of the system, each matching the code on `main` plus the Sprint 6 branch. Data definitions are in `docs/data-dictionary.md`; security details in `docs/security.md`.

## 1. System overview

```mermaid
flowchart LR
  subgraph Sources["Sources (committed as provenance)"]
    C["Saved Clippd pages<br/>data/raw/clippd"]
    P["Official UC Davis result PDFs<br/>data/raw/ucdavis"]
    R["Official rosters<br/>data/roster"]
  end
  subgraph Loaders["Loaders (database owner, by hand, one at a time)"]
    I["asa_golf.ingest"]
    H["asa_golf.historical.load"]
  end
  DB[("Neon PostgreSQL 18.7<br/>hole-level tables · hist_* tables<br/>data_load history")]
  API["FastAPI API (read-only)<br/>asa_golf.api · /api/v1"]
  WEB["Next.js dashboard<br/>Server Components · frontend/"]
  CL["Clerk<br/>(sign-in; not set up yet)"]
  U["Coach / analyst browser"]
  C --> I
  R --> I
  P --> H
  R --> H
  I -- "owner role" --> DB
  H -- "owner role" --> DB
  DB -- "read-only role" --> API
  API -- "JSON over HTTPS<br/>(server to server)" --> WEB
  WEB -- "HTML / RSC" --> U
  U -. "sign-in" .-> CL
  CL -. "JWT template token" .-> WEB
  CL -. "published keys (JWKS)" .-> API
```

- **Separate datasets:** hole-level data (Clippd, 2024-25) and round totals (official PDFs, 2021-22 and 2022-23) go to separate tables and never mix in analytics.
- **Code layers:** `asa_golf/queries.py` is the only analytics code that reads the database; `asa_golf/analytics/` is pure calculation, with no database or web imports (a test enforces it).

## 2. Dashboard and API

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant N as Next.js server (Server Component)
  participant A as FastAPI (asa_golf.api)
  participant D as PostgreSQL (read-only role)
  B->>N: GET /players?season=2024-25
  N->>N: accessToken() (lib/auth.ts): none locally, Clerk token in staging
  N->>A: GET /api/v1/me, /api/v1/players?season=2024-25 (Authorization: Bearer …)
  A->>A: edge middleware: request id, network guard, client address
  A->>A: access_control: rule for the route → authenticate → rate limit → authorize
  A->>D: BEGIN READ ONLY · queries (asa_golf.queries)
  D-->>A: rows
  A->>A: analytics (asa_golf.analytics) → envelope {data, meta}
  A-->>N: 200 JSON (X-Request-ID, no-store)
  N-->>B: streamed HTML, with error states for 401, 403, 429 and 503
```

- **Browser:** it never calls the API, so no CORS headers are sent and no token reaches the browser.
- **Types:** the API client's TypeScript types are generated from the API's OpenAPI document; CI fails if they drift.
- **Filters:** they live in the URL, and React `cache` deduplicates identical API calls within one page render.

## 3. Authentication and authorization

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant CK as Clerk
  participant N as Dashboard server
  participant A as API: security.py
  participant Z as API: authorization.py
  U->>CK: sign in (invite-only)
  N->>CK: getToken({template: "asa-golf-api"})
  CK-->>N: JWT (RS256): iss, aud, sub, azp, exp, iat, roles, player_id
  N->>A: Authorization: Bearer <JWT>
  A->>A: key by kid from JWKS (cached 5 min) · algorithm RS256/ES256
  A->>A: check issuer, audience, expiry (±30 s), lifetime ≤ 15 min, azp (if set)
  alt invalid
    A-->>N: 401 invalid_token (counts against the address's failure budget)
  else valid
    A->>Z: Viewer(id, roles, player_id) and the route's AccessRule
    Z->>Z: rate limit per user and class
    Z->>Z: permissions from roles (athlete only if enabled)
    alt allowed
      Z-->>A: continue to the route
    else refused
      Z-->>N: 403 forbidden (deny by default)
    end
  end
```

| Role | Permissions |
|---|---|
| coach, analyst | `read:team`, `read:players`, `read:operations` |
| admin | `read:operations`, `admin` |
| athlete | `read:own_player`: off until the project manager approves |

The full route matrix is in `docs/security.md`.

## 4. Database entities

```mermaid
erDiagram
  season ||--o{ tournament : "has"
  season ||--o{ roster_membership : "has"
  player ||--o{ roster_membership : "is on"
  source_document ||--o{ tournament : "provenance"
  source_document ||--o{ team_result : "provenance"
  source_document ||--o{ hist_event : "provenance"
  tournament ||--o{ tournament_round : "has"
  course ||--o{ tournament_round : "played on"
  tournament_round ||--o{ hole_par_yards : "hole set-up"
  tournament_round ||--o{ round_score : "scored in"
  player ||--o{ round_score : "plays"
  round_score ||--o{ hole_score : "18 holes"
  tournament ||--o{ team_result : "field"
  school_team ||--o{ team_result : "enters"
  team_result ||--o{ team_round_result : "rounds"
  season ||--o{ hist_event : "has"
  hist_event ||--o{ hist_team_result : "field (as printed)"
  school_team |o--o{ hist_team_result : "only if unambiguous"
  hist_team_result ||--o{ hist_team_round : "rounds"
  hist_event ||--o{ hist_player_result : "UC Davis results"
  roster_membership ||--o{ hist_player_result : "player in that season"
  hist_player_result ||--o{ hist_player_round : "rounds"
  hist_event ||--o{ hist_unresolved_player_result : "held identities"
  hist_unresolved_player_result ||--o{ hist_unresolved_player_round : "rounds"
  data_load {
    int id
    string loader
    string status
    bool changed
    string dataset_fingerprint
  }
```

- **Composite keys:** `tournament_round` is keyed by (tournament, round number). `hole_par_yards`, `round_score` and `team_round_result` reference it through that composite key, so a score cannot exist for a round that was not played.
- **Roster rule:** `hist_player_result` references `roster_membership` (player and season), so a historical result can belong only to a player on that season's official roster.
- **Held identities:** they have no player link at all.
- **Competitors:** they exist only as `school_team` and team-result rows; no competitor player is stored.

## 5. Data ingestion and validation

```mermaid
flowchart TB
  S["Source file<br/>(saved page or official PDF)"] --> PR["Parse<br/>clippd.py · historical/pdf_records.py"]
  PR --> V{"Validate<br/>Pydantic schemas · roster names · totals ·<br/>review decisions"}
  V -- "fails" --> X["Stop: nothing written<br/>(historical: listed for review)"]
  V -- "passes" --> L["run_load (asa_golf/loads.py)"]
  L --> K{"Load lock<br/>(advisory lock)"}
  K -- "held by another load" --> Y["LoadInProgress<br/>(nothing recorded)"]
  K -- "acquired" --> RI["Resolve loads left 'running'<br/>→ failed (interrupted)"]
  RI --> RR["data_load row: running"]
  RR --> TX["One transaction: register source_document (sha256) ·<br/>upsert by natural keys · fingerprint before/after"]
  TX -- "error" --> F["Roll back data · data_load: failed (error type)"]
  TX -- "ok" --> OK["Commit data and data_load: succeeded / partial ·<br/>changed = fingerprint differs"]
  OK --> DV["API data_version moves only if changed"]
```

## 6. Deployment and infrastructure

Today everything runs on one developer machine (the `local` environment). The staging layout below is the **proposed** one (`docs/hosting-comparison.md`; not approved or provisioned).

```mermaid
flowchart LR
  subgraph Local["Today: developer machine (local environment)"]
    LB["Browser"] --> LW["next dev / next start"]
    LW --> LA["uvicorn on 127.0.0.1<br/>local auth · this machine only"]
  end
  subgraph Staging["Proposed staging (needs PM approval)"]
    SB["Invited user's browser"] -- HTTPS --> V["Vercel Hobby<br/>Next.js dashboard"]
    V -- "HTTPS + bearer token" --> R["Render free web service<br/>uvicorn · staging environment<br/>oidc · allowed hosts · rate limits"]
    V -.-> CK["Clerk (invite-only)"]
    R -.-> CK
  end
  LA -- "read-only role" --> N[("Neon PostgreSQL (us-east-2)<br/>pooled host for the API")]
  R -- "read-only role" --> N
  O["Database owner<br/>migrations · loaders · backups<br/>(direct host)"] --> N
  GH["GitHub Actions CI<br/>lint · scans · PostgreSQL 18.7 tests · e2e"] -. "no access to Neon" .- N
```

## Module map

| Path | Responsibility |
|---|---|
| `src/asa_golf/api/app.py` | App factory: middleware (request id, network guard, headers, access log), exception handlers, lifespan |
| `src/asa_golf/api/settings.py`, `envvars.py` | Fail-closed configuration from the environment |
| `src/asa_golf/api/security.py` | Authentication (local, or OIDC tokens from Clerk) |
| `src/asa_golf/api/authorization.py` | Roles, permissions, the route rule registry, `access_control` |
| `src/asa_golf/api/ratelimit.py`, `network.py` | Token buckets; client address and host rules |
| `src/asa_golf/api/database.py` | Engine and pool, read-only sessions |
| `src/asa_golf/api/routes.py`, `models.py` | Routes and response models (contract: `docs/api/api-contract.md`) |
| `src/asa_golf/api/observability.py` | JSON logs without secrets |
| `src/asa_golf/queries.py` | All analytics database reads |
| `src/asa_golf/analytics/` | Pure statistics (`docs/analytics.md`) |
| `src/asa_golf/loads.py` | Load lock, load history, dataset fingerprint, `python -m asa_golf.loads` |
| `src/asa_golf/ingest.py`, `clippd.py`, `schemas.py` | Clippd page parsing, validation and ingest |
| `src/asa_golf/historical/` | Official PDF parsing, review decisions, historical load |
| `src/asa_golf/data_quality.py` | Documented discrepancies attached to responses |
| `frontend/src/lib/` | API client, token seam (`auth.ts`), access logic, formatting |
| `frontend/src/app/`, `components/` | Pages and UI (`docs/design-system.md`) |
