# ASA Golf: API Security and Read-Only Database Access

Status (2026-12-20):
- **Local only:** the API runs only on one machine, and that guard cannot be switched off.
- **Authentication:** implemented (`asa_golf/api/security.py`). Local mode is the default. For `oidc` mode the project manager chose Clerk (2026-12-20); its set-up is below and not done yet.
- **Read-only role:** applied to Neon on 2026-12-20 with the project manager's approval. The local API connects through it (`ASA_GOLF_API_DATABASE_URL` in `.env`). Any other permission change needs the project manager's approval.

## What protects the database today

- **No write endpoints:** the API has only `GET` routes. A test checks the OpenAPI spec for this.
- **Read-only transactions:** every request runs in a read-only transaction (on PostgreSQL, psycopg opens it with `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY`), so a bug cannot write even with a privileged role. A PostgreSQL integration test checks that a write in such a session fails.
- **Local only:**
  - `python -m asa_golf.api` binds to `127.0.0.1` and has no option to bind elsewhere.
  - The app itself refuses, with `403 local_only`, any request whose client address is not `127.0.0.1` or `::1`, or whose `Host` header is not `127.0.0.1`, `localhost` or `[::1]`. The first check holds even if someone starts the server on `0.0.0.0`; the second stops web pages from reaching the local API through DNS rebinding.
  - No CORS headers are sent, so browsers do not let other sites read responses.
- **Credentials:**
  - The connection string is read from the environment on first use: `ASA_GOLF_API_DATABASE_URL`, falling back to `DATABASE_URL` for local development.
  - It is never logged or returned. Database errors become a generic `503 database_unavailable` with no details.
  - `.env` is git-ignored.

## Dedicated read-only Neon role (applied 2026-12-20)

The API does not use the owner role that runs migrations and ingestion. Its role is `asa_golf_api_readonly`.
- It was created with SQL rather than in the Neon console, so it does not join `neon_superuser`.
- It has SELECT on the tables the API reads, and nothing else.
- The password is never in the repository. Locally it is only in the git-ignored `.env`; a deployment keeps it in a secret manager.

Run as the database owner (applied to Neon on 2026-12-20):

```sql
CREATE ROLE asa_golf_api_readonly WITH LOGIN PASSWORD '<generated; kept in a secret manager>';
ALTER ROLE asa_golf_api_readonly SET default_transaction_read_only = on;
ALTER ROLE asa_golf_api_readonly SET statement_timeout = '10s';
ALTER ROLE asa_golf_api_readonly CONNECTION LIMIT 10;

GRANT CONNECT ON DATABASE neondb TO asa_golf_api_readonly;
GRANT USAGE ON SCHEMA public TO asa_golf_api_readonly;
GRANT SELECT ON season, tournament, course, tournament_round, hole_par_yards, player, roster_membership,
                round_score, hole_score, school_team, team_result, team_round_result, source_document,
                hist_event, hist_team_result, hist_team_round, hist_player_result, hist_player_round,
                hist_unresolved_player_result, hist_unresolved_player_round, data_load
    TO asa_golf_api_readonly;
```

- **New tables:** each new table needs an explicit grant. Default privileges are deliberately not used, so new tables are not exposed automatically.
  - The `hist_*` tables (migration `37671f2ff250`) are granted because the `/historical` routes read them. `tests/test_api_security.py` checks that this list names exactly the application's tables.
- **Excluded:** `alembic_version` is not granted.

Verification, run as the database owner: `can_read` should be true for every table except `alembic_version`, and `can_write` false for all. The schema check should return false.

```sql
SELECT tablename,
       has_table_privilege('asa_golf_api_readonly', quote_ident(tablename), 'SELECT') AS can_read,
       has_table_privilege('asa_golf_api_readonly', quote_ident(tablename), 'INSERT,UPDATE,DELETE,TRUNCATE') AS can_write
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;
SELECT has_schema_privilege('asa_golf_api_readonly', 'public', 'CREATE');
```

The API then gets its own connection string, `ASA_GOLF_API_DATABASE_URL` (scheme `postgresql+psycopg://`, `sslmode=require`). Ingestion and migrations keep using the owner's `DATABASE_URL`.

Tested, without touching Neon: `tests/test_postgres.py` runs the statements above verbatim, except for a test password and the database name, on the throwaway PostgreSQL in CI (version 18.7, as on Neon). It checks the privileges, that a write fails, and that the API serves every route type through the role.

Applied on 2026-12-20, after the project manager's approval:
1. A random 40-character password was generated locally, and the statements above ran as the owner in one transaction.
2. Verified on Neon:
   - The role is not a superuser and cannot create roles or databases. It belongs to no other role.
   - Its settings: read-only transactions by default, a 10 s statement timeout, and at most 10 connections.
   - It reads all 20 application tables. Reading `alembic_version` is refused (`42501`), and so are writes and `CREATE TABLE` (`25006`).
   - No row count changed.
3. `ASA_GOLF_API_DATABASE_URL` in the local `.env` points at the role. Through it, 17 of the 18 routes were called, all with `200`. The last one reads tables already checked above.

Neon records SQL statements in `pg_stat_statements`, so this password can be read there, but only by roles that can already read every statement (the owner and the Neon console). Before any deployment, rotate it without SQL: reset it in the Neon console (or run `neon roles reset-password asa_golf_api_readonly`), then update `.env` or the secret manager.

### Pending: load history (needs the project manager's authorization)

Migration `c364d60a1537` (Sprint 5) adds `data_load`, the load history that the API reads for `data_version`. The SQL above already grants it for a new database. On Neon the role was created before the table existed, so the steps are:
1. Back up and apply the migration as described in `docs/deployment.md`.
2. Grant the role read access to the new table:

```sql
GRANT SELECT ON data_load TO asa_golf_api_readonly;
```

Until both are done, the API detects that the role cannot read the table and falls back to ingestion times. `/dataset` then reports `load_history_available: false`. A PostgreSQL test covers both states. The loaders refuse to run until the migration is applied.

Rollback is in `docs/deployment.md`.

## Authentication (implemented)

Every route depends on `asa_golf.api.security.current_viewer`. The mode comes from `ASA_GOLF_AUTH_MODE`. Start-up fails on an unknown mode or incomplete settings, so a misconfigured API never runs.

| Mode | Use | How a request is authenticated |
|---|---|---|
| `local` (default) | Development on one machine | No credentials: every request is the local developer (`analyst` role). Safe only because of the local-only guard, which stays on in every mode |
| `oidc` | Any shared use, after the deployment checklist in `docs/deployment.md` | `Authorization: Bearer <access token>`: a JWT from the identity provider (Clerk, chosen by the project manager on 2026-12-20) |

OIDC settings:

| Variable | Meaning |
|---|---|
| `ASA_GOLF_OIDC_ISSUER` | The provider's issuer URL; tokens must carry exactly this `iss` |
| `ASA_GOLF_OIDC_AUDIENCE` | The API's client or application id; tokens must carry this `aud` |
| `ASA_GOLF_OIDC_JWKS_URL` | The provider's published signing keys (`https` only). The key set is cached for 5 minutes, so a key the provider withdraws stops working within 5 minutes. A token with an unknown key id triggers a re-fetch, which PyJWT rate-limits |
| `ASA_GOLF_OIDC_ROLES_CLAIM` | The claim that lists the viewer's roles (default `roles`) |

Token checks (PyJWT):
- **Algorithms:** only `RS256` and `ES256`. HMAC-signed and unsigned tokens are refused, so knowing the provider's public key cannot forge a token.
- **Required claims:** `exp`, `iat`, `iss`, `aud` and `sub`. Issuer and audience must match. Clock leeway is 30 seconds.
- **Signature:** checked against the provider's published key, chosen by the token's `kid`. The token's `alg` must be that key's algorithm, so a token cannot pair an allowed algorithm with a key of another type.

| Response | When |
|---|---|
| `401 not_authenticated` (`WWW-Authenticate: Bearer`) | No bearer token |
| `401 invalid_token` (`WWW-Authenticate: Bearer error="invalid_token"`) | Bad signature, expired, wrong issuer or audience, or a missing claim |
| `403 forbidden` | Valid token, but no role that may read |
| `403 local_only` | Request not made on this machine, in any mode |
| `503 authentication_unavailable` | The provider's keys could not be fetched |

Roles (from the roles claim; other values are ignored):

| Role | Access now | Notes |
|---|---|---|
| `coach` | Every route | |
| `analyst` | Every route | The local development viewer has this role |
| `player` | **Refused (403)** | Self-service needs a PM decision on how an athlete's account maps to her player record. Until then the API does not expose athletes' data to athletes, including other athletes' data |

### Clerk (project manager's choice, 2026-12-20)

Clerk works with `oidc` mode as it is; no code change is needed.
- Clerk's ordinary session tokens have no `aud` claim, so the API refuses them (`401 invalid_token`).
- The dashboard must ask for a token from a JWT template instead. That token is signed with RS256 and carries `exp`, `iat`, `iss`, `sub` and the template's claims.

To do, in the Clerk dashboard:
1. Create the application. A development instance is enough while everything stays on one machine. A production instance needs a domain the project owns.
2. Restrict sign-up to invited accounts, then invite the coaches and analysts.
3. Give each account its role in public metadata: `{"roles": ["coach"]}` or `{"roles": ["analyst"]}`. An account without one is refused (`403 forbidden`).
4. Create a JWT template named `asa-golf-api`. Keep Clerk's default signing key and use a 60-second lifetime:

   ```json
   {"aud": "asa-golf-api", "roles": "{{user.public_metadata.roles}}"}
   ```

5. Set the API's variables. The Frontend API URL is on Clerk's API keys page; it is not a secret.

| Variable | Value |
|---|---|
| `ASA_GOLF_AUTH_MODE` | `oidc` |
| `ASA_GOLF_OIDC_ISSUER` | The Frontend API URL, for example `https://<instance>.clerk.accounts.dev`, exactly as shown and without a trailing slash |
| `ASA_GOLF_OIDC_AUDIENCE` | `asa-golf-api` |
| `ASA_GOLF_OIDC_JWKS_URL` | The Frontend API URL followed by `/.well-known/jwks.json` |
| `ASA_GOLF_OIDC_ROLES_CLAIM` | `roles` (the default) |

- **Secret key:** the API never needs Clerk's secret key (`sk_…`); it checks signatures against Clerk's published keys. Never put the secret key in this repository.
- **Dashboard:** it signs users in with Clerk's SDK, calls `getToken({ template: "asa-golf-api" })`, and sends the token as `Authorization: Bearer <token>`.
- **Data held by Clerk:** the dashboard users' accounts (name, email). No golf data goes to Clerk.
- **`azp` not checked:** Clerk recommends checking it against the allowed origins, to stop cross-site requests that carry its session cookie. This API reads tokens only from the `Authorization` header, never from cookies, and the `aud` claim already limits it to this template.

Still needed:
- **Clerk:** the set-up above, then the Frontend API URL for the settings.
- **Docs and spec:** `/api/v1/docs` and `/api/v1/openapi.json` are served without a token. They contain no data, but they should be disabled or protected in a deployment (`docs/deployment.md`).

The dashboard shows named student-athletes' performance data. Even though tournament scores are public, analytics about individuals should be limited to authorised staff and, once approved, the athlete.

## Data the API will never return

- **Competitor players:** no competitor player data. None is stored, and tests scan the responses for competitor names taken from the Clippd pages and from the 17 historical PDFs.
- **Held identities as players:** UC Davis results whose identity is held (Linette Jun, Alexandra Tomita) appear only in an event's `unresolved_entries`, marked `held`. They have no player id and are never in player lists, summaries or statistics, and a test checks every player and season response for their names.
- **Database details:** no connection details, credentials or stack traces.
