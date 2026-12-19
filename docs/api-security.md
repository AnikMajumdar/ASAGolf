# ASA Golf: API Security and Read-Only Database Access

Status: the API runs locally only. Nothing in this document has been applied to Neon. Creating the role or changing any permission needs approval.

## What protects the database today

- **No write endpoints:** the API has only `GET` routes. A test checks the OpenAPI spec for this.
- **Read-only transactions:** every request runs in a read-only transaction (`SET TRANSACTION READ ONLY` on PostgreSQL), so a bug cannot write even with a privileged role. A PostgreSQL integration test checks that a write in such a session fails.
- **Local only:**
  - `python -m asa_golf.api` binds to `127.0.0.1` and has no option to bind elsewhere.
  - The app itself refuses, with `403 local_only`, any request whose client address is not `127.0.0.1` or `::1`, or whose `Host` header is not `127.0.0.1`, `localhost` or `[::1]`. The first check holds even if someone starts the server on `0.0.0.0`; the second stops web pages from reaching the local API through DNS rebinding.
  - No CORS headers are sent, so browsers do not let other sites read responses.
- **Credentials:**
  - The connection string is read from the environment on first use: `ASA_GOLF_API_DATABASE_URL`, falling back to `DATABASE_URL` for local development.
  - It is never logged or returned. Database errors become a generic `503 database_unavailable` with no details.
  - `.env` is git-ignored.

## Dedicated read-only Neon role (proposed, not applied)

The API should not use the owner role that runs migrations and ingestion. Proposed role: `asa_golf_api_readonly`.
- Create it with SQL rather than in the Neon console, so it does not join `neon_superuser`.
- Grant SELECT on the tables the API reads, and nothing else.
- Store the password in a secret manager, never in the repository.

Run as the database owner, after approval:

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
                hist_unresolved_player_result, hist_unresolved_player_round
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

## Authentication (designed, not implemented)

- **Hook:** every route depends on `asa_golf.api.security.current_viewer`. In local development it always returns a local viewer. To add authentication, replace that one function: for example, verify a signed token from the university's identity provider (SSO / OIDC) and map it to roles. No route changes are needed.
- **Suggested roles:**

| Role | Access |
|---|---|
| `coach` | Everything |
| `player` | Their own profile and team-level views |
| `analyst` | Everything, read only |

- **Before the API is shared beyond one machine:**
  1. authentication enabled;
  2. HTTPS;
  3. CORS limited to the dashboard's origin;
  4. rate limiting;
  5. the read-only role above;
  6. the local-only guard in `asa_golf/api/app.py` (`LOCAL_CLIENTS`, `LOCAL_HOSTS`) deliberately replaced by the deployment's allowed host names and proxy settings.

  The dashboard shows named student-athletes' performance data. Even though tournament scores are public, analytics about individuals should be limited to authorised staff and the athlete.

## Data the API will never return

- **Competitor players:** no competitor player data. None is stored, and a test scans the API responses for competitor names taken from the source pages.
- **Database details:** no connection details, credentials or stack traces.
