# ASA Golf: Security

Status on 2026-12-24. Every control below is implemented and tested in this repository unless the status says otherwise. The API and dashboard are deployed on Vercel for the UC Davis Women's Golf club, with open registration (`docs/deployment.md`).

| Area | Status |
|---|---|
| Authentication (Clerk tokens, verified by the API) | **Live** since 2026-12-23 on a Clerk development instance. Tested with a local test identity provider, and with real Clerk sign-in and tokens locally and on the deployment (`npm run e2e:auth`) |
| Authorization (roles, deny by default) | Implemented and tested for every route and role. Since Sprint 8 every signed-in account has the standard `member` role (open registration, PM decision). **Since 2026-12-24 every account is also `admin`** (the PM's temporary decision; `ASA_GOLF_OIDC_DEFAULT_ROLE=member,admin`) |
| Athlete access | **Off** until the project manager approves the athlete data policy |
| Read-only database role for the API | Applied on Neon (2026-12-20); `data_load` grant added 2026-12-21; password rotated 2026-12-23; re-verified 2026-12-24 |
| Read-only backup role | Created on Neon 2026-12-24 for the automated backups; verified (reads 22 of 22 tables, writes none) |
| Neon Data API grants on application tables | **Revoked on Neon 2026-12-21** (they allowed writes). On 2026-12-24 both services still answered (the Data API with `401`, Neon Auth with open email sign-up and no accounts); turning them off in the console is still to do ("Neon Data API grants" below) |
| Rate limiting, connection pool limits, request timeouts | Implemented and tested |
| Staging network rules (allowed hosts, trusted proxies, HTTPS) | Implemented, tested and **deployed on Vercel** |
| Secret scanning, dependency scanning | In CI |

## Threat model

What is protected:
- **Individual performance analytics of named UC Davis student-athletes.** Tournament scores are public, but analytics about individuals are for signed-in club members. Since Sprint 8 anyone who registers is a member (project manager's decision), so sign-in protects them from anonymous visitors and crawlers, not from someone willing to create an account.
- **The integrity of the dataset.** Values come from official sources and documented decisions; nothing may change them silently.
- **Credentials:** the Neon owner role, the API's read-only role, and the dashboard's Clerk keys (once created).
- **Free-tier capacity.** Exhausting it would take the service down (`docs/operations.md`).

| Threat | Controls | Tested in |
|---|---|---|
| Anyone on the internet reads data without an account | Every data route needs a verified token; staging refuses to start without `oidc`. Anyone may create an account (open sign-up, PM decision), and every account reads the golf data: that is the approved policy, so sign-in is what keeps out anonymous access and crawlers, and it lets an admin ban an account | `tests/test_api_access.py`, `frontend/e2e-auth` |
| A signed-in user gives herself a role | Roles come only from Clerk public metadata, which users cannot write (the sign-in tests try, from the user's own browser), and from the API's default roles; unsafe metadata, headers and parameters are never read for roles. The default roles can only be `member`, or `member,admin` by the project manager's decision (start-up fails otherwise). **While `admin` is a default (since 2026-12-24) every account is an administrator by design**; administration is then read-only status, and must be closed before any administrative feature is added | `tests/test_api_access.py`, `tests/test_api_auth.py`, `frontend/e2e-auth` |
| A signed-in user reads more than her role allows (an athlete reading another athlete) | Central rules, deny by default, the athlete's player id only from her verified token, the `player_id` filter needs `read:players` | `tests/test_api_access.py` |
| Forged, altered, expired or replayed tokens | Signature against Clerk's published keys (RS256/ES256 only), issuer, audience, expiry, lifetime at most 15 minutes, optional `azp` | `tests/test_api_auth.py`, `tests/test_api_access.py` |
| A removed role keeps working | Roles are read from each token; tokens live at most `ASA_GOLF_OIDC_MAX_TOKEN_LIFETIME_SECONDS` (Clerk template: 60 s) | `tests/test_api_access.py` |
| The API writes or deletes data (bug or injection) | Only `GET` routes; read-only transactions; a database role without write privileges | `tests/test_api.py`, `tests/test_postgres.py` |
| Credentials leak | Never committed (CI scanning), never logged, never in responses or error messages; the API needs no Clerk secret key | `scripts/check_secrets.sh`, gitleaks, `tests/test_api_operations.py` |
| Request floods or quota exhaustion | Rate limits per user and per address; bounded pool; statement timeout; readiness checks cached | `tests/test_api_operations.py`, `docs/performance.md` |
| DNS rebinding or host-header attacks | Local: loopback client and Host only. Staging: exact allowed host names | `tests/test_api.py`, `tests/test_api_operations.py` |
| Spoofed client addresses | `X-Forwarded-For` read only from trusted proxies, from the right | `tests/test_api_operations.py` |
| Competitor or held-identity data exposed | None stored for competitors; held identities never players; response scans | `tests/test_api.py` |
| Vulnerable dependencies | Locked versions; `pip-audit` and `npm audit` in CI | `.github/workflows/ci.yml` |

## Authentication

Every route except `/api/v1/livez` and `/api/v1/readyz` passes through `asa_golf.api.authorization.access_control`, which authenticates the caller (`asa_golf.api.security`), applies the rate limit, and then authorizes. The mode comes from `ASA_GOLF_AUTH_MODE`. Start-up fails on an unknown mode or incomplete settings, so a misconfigured API never runs.

| Mode | Use | How a request is authenticated |
|---|---|---|
| `local` (default) | Development on one machine | No credentials: every request is the local developer (`admin` and `analyst`). Safe only because the `local` environment refuses requests from other machines; the `staging` environment refuses to start in this mode |
| `oidc` | Staging and any shared use | `Authorization: Bearer <access token>`: a JWT from Clerk's `asa-golf-api` JWT template |

Token checks (PyJWT):
- **Signature:** checked against Clerk's published key, chosen by the token's `kid`. Only `RS256` and `ES256` are accepted; HMAC-signed and unsigned tokens are refused, so knowing the public key cannot forge a token. The token's `alg` must match the key's algorithm.
- **Claims:** `exp`, `iat`, `iss`, `aud` and `sub` are required; issuer and audience must match exactly; `nbf` is checked when present. Clock leeway is 30 seconds (`ASA_GOLF_OIDC_LEEWAY_SECONDS`).
- **Lifetime:** `exp - iat` must be at most `ASA_GOLF_OIDC_MAX_TOKEN_LIFETIME_SECONDS` (default 900). This bounds how long a token outlives a role change.
- **Authorized party:** when `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` lists origins, `azp` must be one of them. **Leave it empty for this dashboard:** Clerk puts the requesting origin in tokens a browser obtains, but the dashboard's server mints its tokens through Clerk's Backend API, and those carry no `azp` (verified on 2026-12-23 by decoding a template token's claims). The audience `asa-golf-api` already ties the token to this API.
- **Keys and rotation:** the key set (JWKS) is fetched over HTTPS only, with a 5-second timeout, and cached for 5 minutes. A token signed with an unknown key id causes a re-fetch, so a new key works at once; a withdrawn key stops working within 5 minutes.
- **Identity:** `sub` (the Clerk user id), the roles claim (`ASA_GOLF_OIDC_ROLES_CLAIM`, default `roles`), and the player-id claim (`ASA_GOLF_OIDC_PLAYER_ID_CLAIM`, default `player_id`) come only from the verified token. Unknown roles are ignored; role names are exact and lower-case.

| Response | When |
|---|---|
| `401 not_authenticated` (`WWW-Authenticate: Bearer`) | No bearer token |
| `401 invalid_token` (`WWW-Authenticate: Bearer error="invalid_token"`) | Bad signature or algorithm, expired, too long-lived, wrong issuer, audience or `azp`, or a missing claim |
| `403 forbidden` | Valid token, but the roles do not allow this route (see the matrix below) |
| `429 rate_limited` | Too many requests, or too many rejected tokens from this address |
| `503 authentication_unavailable` | Clerk's keys could not be fetched |

Error messages are generic and never say which check failed.

### Clerk set-up (done 2026-12-23)

The API never needs Clerk's secret key (`sk_…`): it checks signatures against Clerk's published keys. The dashboard's server needs it to mint the API token; it is a Vercel sensitive variable of the dashboard project and, locally, in the git-ignored `frontend/.env.local` (`clerk env pull`). Never in this repository, chat or CI logs.

What exists, created with the Clerk CLI under the account that owns the project's Clerk applications:

1. **Application:** "ASA Golf" (`clerk apps list` shows its id), **development** instance, Frontend API `https://crucial-anteater-8018.clerk.accounts.dev`. A production instance needs a domain the project owns; until then the sign-in form shows "Development mode", and Clerk allows 100 users.
2. **Sign-ups:** `sign_up_mode: public` since 2026-12-23 (it was `restricted`, invitations only): anyone can create an account. Since Sprint 8 (2026-12-24) the API gives every signed-in account the `member` role (`ASA_GOLF_OIDC_DEFAULT_ROLE=member`), so a new account reads the golf data at once (`docs/deployment.md`, "Accounts and access"). Clerk's "Challenge suspicious sign-ups" protection is on by default for new applications (not readable through the CLI; the Clerk dashboard's Protections page shows it). Sign-in: email code, password (15 characters at least, checked against known breaches) or Google. Accounts lock after 10 failed attempts.
3. **Roles:** every account is a `member` through the API's default role. Other roles are set in each user's **public** metadata (only Clerk's dashboard and backend API can write it), e.g. `{"roles": ["admin"]}`. Never use unsafe metadata, which users can edit themselves. **Never give a `+clerk_test` account a role:** on a development instance anyone can sign in to such an address with the code `424242`, and the two test accounts are named in this public repository. Athletes, once approved: `{"roles": ["athlete"], "player_id": 12}`, where 12 is her `player_id` in the API.
4. **JWT template** `asa-golf-api`: RS256, lifetime 60 seconds, clock skew 5 seconds, default signing key:

   ```json
   {"aud": "asa-golf-api", "roles": "{{user.public_metadata.roles}}", "player_id": "{{user.public_metadata.player_id}}"}
   ```

   A token minted from it carries `aud`, `exp`, `iat`, `iss`, `jti`, `nbf`, `sub`, `roles` and `player_id` (null unless set), and no `azp`.
5. **Test accounts** for the automated sign-in tests: `asa-golf-coach+clerk_test@example.com` (`{"roles": ["coach"]}`) and `asa-golf-norole+clerk_test@example.com` (no role). `+clerk_test` addresses receive no email; only development instances accept them.
6. **API settings** (on Vercel: `docs/deployment.md`):

| Variable | Value |
|---|---|
| `ASA_GOLF_AUTH_MODE` | `oidc` |
| `ASA_GOLF_OIDC_ISSUER` | `https://crucial-anteater-8018.clerk.accounts.dev`, exactly as the tokens' `iss`, without a trailing slash |
| `ASA_GOLF_OIDC_AUDIENCE` | `asa-golf-api` |
| `ASA_GOLF_OIDC_JWKS_URL` | `https://crucial-anteater-8018.clerk.accounts.dev/.well-known/jwks.json` |
| `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` | Not set (see "Authorized party" above) |
| `ASA_GOLF_OIDC_ROLES_CLAIM`, `ASA_GOLF_OIDC_PLAYER_ID_CLAIM` | `roles` and `player_id` (the defaults) |

7. **Dashboard:** `ASA_GOLF_DASHBOARD_AUTH=clerk` with both keys. `frontend/src/proxy.ts` sends anyone not signed in to `/sign-in`; the token seam (`frontend/src/lib/auth.ts`) asks Clerk once per page render for `getToken({ template: "asa-golf-api" })` and sends it as `Authorization: Bearer <token>` from the server. The API reads tokens only from that header, never from cookies. Without both keys the dashboard shows "sign-in is not configured" and never starts Clerk's keyless mode.

Data held by Clerk: the dashboard users' accounts (name, email). No golf data goes to Clerk.

## Roles and authorization

`asa_golf/api/authorization.py` holds all of it.

| Role | Permissions | Who |
|---|---|---|
| `member` | `read:team`, `read:players`, `read:operations` | Every signed-in account (the API's default role, `ASA_GOLF_OIDC_DEFAULT_ROLE=member`): the standard registered user |
| `coach` | `read:team`, `read:players`, `read:operations` | Coaching staff |
| `analyst` | `read:team`, `read:players`, `read:operations` | Project analysts. Same access as coaches: separating them is a policy change for the project manager |
| `admin` | `read:operations`, `admin` | Whoever operates the service; with the default role an admin also reads the golf data. Granted in Clerk, or to every account through the default roles (on since 2026-12-24, temporarily) |
| `athlete` | `read:own_player` | **Off** until approved. Then only her own record (her `player_id` claim) on the routes marked **own**. With the default role an athlete's account reads what every member reads |

- **Deny by default:** a route without a rule answers `403`, and a test checks that every route has a rule.
- **Roles only from verified claims:** headers, query parameters and anything else the client sends never add a role. A token's roles are the union of its known roles.
- **No escalation through parameters:** an athlete may only use her own id in the path. Disguised ids (`007`, `+7`) are refused. The `player_id` filter on team routes needs `read:players`.
- **Revocation:** removing a role in Clerk takes effect with the next token, at most one token lifetime later (60 s with the template above). Deleting or banning the user in Clerk stops new tokens.
- **`/api/v1/me`** tells the dashboard who the caller is and what their roles allow. The dashboard uses it to choose what to show, but the API enforces every permission on every route.

## Access-control matrix

Every route has exactly one rule (`asa_golf/api/authorization.py`, `ROUTE_RULES`); a route without one is refused. `tests/test_api_access.py` checks that this table and the code agree, and calls every route as every role.

- **member** is the role every signed-in account has when the default role is on (production); **no role** is a token without any known role while it is off.
- **yes**: allowed. **no**: `403 forbidden`. **own**: an athlete's own player record only (her verified `player_id` claim), and only once athlete access is enabled (`ASA_GOLF_ATHLETE_ACCESS`, off until the project manager approves the athlete policy). While it is off, the athlete column is **no** everywhere except `public` and `authenticated` routes.
- **Player filter `players`**: the `player_id` query parameter selects one player's individual data, so it also needs `read:players`.
- Without a valid token (oidc mode), every route except `public` ones answers `401`.

<!-- access-matrix:start -->
| Route (GET) | Rule | Rate class | Player filter | admin | coach | analyst | member | athlete | no role |
|---|---|---|---|---|---|---|---|---|---|
| `/api/v1/livez` | public | unauthenticated | — | yes | yes | yes | yes | yes | yes |
| `/api/v1/readyz` | public | unauthenticated | — | yes | yes | yes | yes | yes | yes |
| `/api/v1/me` | authenticated | read | — | yes | yes | yes | yes | yes | yes |
| `/api/v1/health` | operations | read | — | yes | yes | yes | yes | no | no |
| `/api/v1/dataset` | operations | read | — | yes | yes | yes | yes | no | no |
| `/api/v1/admin/runtime` | admin | admin | — | yes | no | no | no | no | no |
| `/api/v1/seasons` | team | read | — | no | yes | yes | yes | no | no |
| `/api/v1/tournaments` | team | read | — | no | yes | yes | yes | no | no |
| `/api/v1/tournaments/{tournament_id}/team-results` | team | read | — | no | yes | yes | yes | no | no |
| `/api/v1/tournaments/{tournament_id}/segments` | team | expensive | players | no | yes | yes | yes | no | no |
| `/api/v1/tournaments/{tournament_id}/holes` | team | expensive | players | no | yes | yes | yes | no | no |
| `/api/v1/tournaments/{tournament_id}/scorecards` | players | read | — | no | yes | yes | yes | no | no |
| `/api/v1/courses/{course_id}/holes` | team | expensive | players | no | yes | yes | yes | no | no |
| `/api/v1/team/results` | team | read | — | no | yes | yes | yes | no | no |
| `/api/v1/team/timeline` | team | expensive | — | no | yes | yes | yes | no | no |
| `/api/v1/team/scoring` | team | expensive | — | no | yes | yes | yes | no | no |
| `/api/v1/team/segments` | team | expensive | players | no | yes | yes | yes | no | no |
| `/api/v1/players` | players | expensive | — | no | yes | yes | yes | no | no |
| `/api/v1/players/{player_id}/summary` | own_player | expensive | — | no | yes | yes | yes | own | no |
| `/api/v1/players/{player_id}/trends` | own_player | expensive | — | no | yes | yes | yes | own | no |
| `/api/v1/players/{player_id}/scoring` | own_player | read | — | no | yes | yes | yes | own | no |
| `/api/v1/historical/events` | team | read | — | no | yes | yes | yes | no | no |
| `/api/v1/historical/events/{event_id}` | players | read | — | no | yes | yes | yes | no | no |
| `/api/v1/historical/players` | players | expensive | — | no | yes | yes | yes | no | no |
| `/api/v1/historical/players/{player_id}` | own_player | read | — | no | yes | yes | yes | own | no |
<!-- access-matrix:end -->

## Database access

Two roles, two connection strings:

| Role | Used by | Variable | Privileges |
|---|---|---|---|
| `neondb_owner` | Migrations, loaders, backups (by hand, by the database owner) | `DATABASE_URL` | Owner of the tables |
| `asa_golf_api_readonly` | The API | `ASA_GOLF_API_DATABASE_URL` | `SELECT` on the application tables, nothing else |
| `asa_golf_backup` | The backup workflow (`.github/workflows/backup.yml`) | `BACKUP_DATABASE_URL` (a GitHub Actions secret) | `SELECT` on every table and sequence in `public`, nothing else |

The `staging` environment refuses to start when `DATABASE_URL` is in the API's environment, so the owner's credentials can never reach the running API.

### The API's read-only role (applied to Neon 2026-12-20; `data_load` granted 2026-12-21)

- It was created with SQL rather than in the Neon console, so it does not join `neon_superuser`.
- It has SELECT on the tables the API reads, and nothing else. Its sessions are read-only by default, statements stop after 10 seconds, and it may hold at most 10 connections.
- The password is never in the repository. Locally it is only in the git-ignored `.env`; a deployment keeps it in the host's secret store.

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

- **New tables:** each new table needs an explicit grant. Default privileges are deliberately not used, so new tables are not exposed automatically. `tests/test_api_security.py` checks that this list names exactly the application's tables, and `tests/test_postgres.py` runs these statements verbatim (with a test password and database name) on PostgreSQL 18.7.
- **Excluded:** `alembic_version`.
- **On Neon** the role was created before `data_load` existed; `GRANT SELECT ON data_load TO asa_golf_api_readonly;` was run on 2026-12-21, right after migration `c364d60a1537` (`docs/runbooks/database-migrations.md`).

Verification, run as the database owner: `can_read` should be true for every table except `alembic_version`, and `can_write` false for all. The schema check should return false.

```sql
SELECT tablename,
       has_table_privilege('asa_golf_api_readonly', quote_ident(tablename), 'SELECT') AS can_read,
       has_table_privilege('asa_golf_api_readonly', quote_ident(tablename), 'INSERT,UPDATE,DELETE,TRUNCATE') AS can_write
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;
SELECT has_schema_privilege('asa_golf_api_readonly', 'public', 'CREATE');
```

Verified on Neon on 2026-12-21: the role reads 21 of 22 tables (not `alembic_version`), writes none, cannot create in `public`, and belongs to no other role. Even after `SET TRANSACTION READ WRITE`, its `INSERT`, `UPDATE`, `DELETE` and `CREATE TABLE` fail with `permission denied`. All 21 API routes answered `200` through it.

**Password rotation.** Neon records top-level SQL statements in `pg_stat_statements` (`track_utility` and `save` are on), so the password in the original `CREATE ROLE` can be read there by roles that can already read every statement (the owner and the Neon console). It was therefore rotated on 2026-12-23, in a way that keeps the new password out of any recorded statement:

- **Preferred:** the Neon console (Roles → Reset password) or `neon roles reset-password asa_golf_api_readonly`, then update the secret store and `.env`.
- **With SQL, as the owner** (used on 2026-12-23, because no console login was available): send the password as a bound parameter to a session-temporary function, so the recorded top-level statement holds only `$1` and the nested `ALTER ROLE` is not recorded (`pg_stat_statements.track = top`; `log_statement = none`; `log_min_error_statement = panic`). Neon accepts only plaintext passwords (a pre-computed SCRAM verifier is refused by its control plane), so `\password` in psql does not work.

  ```python
  # psycopg 3 binds parameters on the server; generate the password with secrets.token_urlsafe(32) and never print it
  conn.execute("""CREATE FUNCTION pg_temp.asa_set_ro_password(p text) RETURNS void LANGUAGE plpgsql AS $f$
                  BEGIN EXECUTE format('ALTER ROLE asa_golf_api_readonly PASSWORD %L', p); END $f$""")
  conn.execute("SELECT pg_temp.asa_set_ro_password(%s)", (new_password,))
  ```

- **Afterwards:** check that the new URL connects on the pooled and direct hosts and the old one is refused, then update every place that holds it (`.env` with mode 600, and the API host's secret store).

### The backup role (created on Neon 2026-12-24)

Read-only, like the API's role, but it also reads `alembic_version` (a backup must record the schema revision) and sequences. Run as the database owner, with the password set as in "Password rotation" below so that it never appears in `pg_stat_statements`:

```sql
CREATE ROLE asa_golf_backup WITH LOGIN NOINHERIT CONNECTION LIMIT 3;
ALTER ROLE asa_golf_backup SET default_transaction_read_only = on;
ALTER ROLE asa_golf_backup SET statement_timeout = '5min';
GRANT CONNECT ON DATABASE neondb TO asa_golf_backup;
GRANT USAGE ON SCHEMA public TO asa_golf_backup;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO asa_golf_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO asa_golf_backup;
-- then the password, through pg_temp.asa_set_..._password(%s) as below
```

Verified on 2026-12-24: it reads 22 of 22 tables, writes none, cannot create in `public`, belongs to no role, and `neon_auth` refuses it; an `UPDATE` and a `CREATE TABLE` fail. Each new table needs `GRANT SELECT ON <table> TO asa_golf_backup;`. To rotate its password, follow "Password rotation" with this role's name, then update the `BACKUP_DATABASE_URL` secret.

### Neon Data API grants (revoked 2026-12-21)

<!-- data-api-revocation -->
The Neon project has the **Data API** (PostgREST) and **Neon Auth** enabled. The project does not use either. Enabling the Data API had granted its `authenticated` role `SELECT`, `INSERT`, `UPDATE` and `DELETE` on every table in `public`, including `alembic_version`. It had also set default privileges that would grant the same on every future table. No row-level security was enabled. Any request the Data API accepted for that role (for example with a token from a Neon Auth account) could therefore have changed or deleted the dataset; whether anyone could obtain such a token depends on Neon Auth's sign-up settings, which were not inspected. This was found in the Sprint 6 permission review; `anonymous` had no table access. The grants were removed on 2026-12-21, in one transaction, after a verified backup and a rehearsal on a restored copy. Run as the database owner:

```sql
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public REVOKE ALL ON TABLES FROM authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public REVOKE ALL ON SEQUENCES FROM authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM authenticated;
REVOKE USAGE ON SCHEMA public FROM authenticated;
```

- **Verified on Neon:** `authenticated` and `anonymous` read 0 of 22 tables and write none; no default privileges name `authenticated`; no data changed (same content fingerprint before and after).
- **Tested:** `tests/test_postgres.py` runs these statements on PostgreSQL 18.7 after granting what the Data API grants.
- **Still to do (project manager, Neon console; no credentials for it were available in Sprint 8):**
  1. Sign in at https://console.neon.tech and open the project that holds the `neondb` database.
  2. **Data API:** the project's Data API page → turn it off (disable). Do not create or reset roles there.
  3. **Neon Auth:** the project's Auth page → turn it off (disable, or delete the auth integration). Neon Auth has no users (checked 2026-12-24), so nothing is lost.
  4. Check from a machine with the owner's `.env`: `uv run --env-file .env python scripts/check_neon_services.py` must print `off` for both (exit status 0). On 2026-12-24 it printed `ON` for both.
  5. Run the privilege verification above; turning the Data API on again later may re-create its grants.
  - The `neon_auth` schema holds Neon Auth's own empty tables (no users); leave it to Neon.
- **To undo** (not recommended): `GRANT USAGE ON SCHEMA public TO authenticated; GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated;`.

## Secrets

| Secret | Where it lives | Never |
|---|---|---|
| `DATABASE_URL` (owner) | The database owner's local `.env` (git-ignored); a password manager | In the API's environment, CI, the repository, logs |
| `ASA_GOLF_API_DATABASE_URL` (read-only role) | Local `.env`; the API host's secret store | In the repository, logs, responses |
| Clerk secret key (`sk_…`) | The dashboard's Vercel project (sensitive variable); locally `frontend/.env.local` (git-ignored) | Anywhere in the API, the repository, chat or CI logs |
| `BACKUP_DATABASE_URL` (backup role) | A GitHub Actions secret; the owner's local `.env` | In the repository, logs |
| `BACKUP_PASSPHRASE` (encrypts the backups) | A GitHub Actions secret; a password manager; the owner's local `.env` | In the repository, logs. Losing every copy makes the automated backups unreadable |
| Clerk publishable key, Frontend API URL | Configuration (not secret) | — |

- **Scanning:** CI fails if a credential is committed. `scripts/check_secrets.sh` checks the project's own patterns (Neon passwords and hosts, URLs with passwords, GitHub tokens), and gitleaks scans the full history (`.gitleaks.toml`).
- **Loading locally:** `uv run --env-file .env …`. The URL contains `&`, so `source .env` silently fails.
- **If a secret leaks:** rotate it first (Neon console: reset the role's password; Clerk: roll the key), then remove it from wherever it leaked. Rewriting git history does not un-leak a pushed secret. See `docs/runbooks/incident-response.md`.

## Network, HTTPS, CORS and headers

- **Local environment** (`ASA_GOLF_ENVIRONMENT=local`, the default):
  - The API answers only requests whose client address is `127.0.0.1` or `::1` and whose `Host` is `127.0.0.1`, `localhost` or `[::1]` (`403 local_only`).
  - The address check holds even if someone starts the server on `0.0.0.0`; the Host check stops web pages from reaching the local API through DNS rebinding.
- **Staging** (`ASA_GOLF_ENVIRONMENT=staging`):
  - Only exact host names in `ASA_GOLF_ALLOWED_HOSTS` are answered (`400 invalid_host`). Responses carry HSTS.
  - TLS ends at the host's proxy.
  - The client address for rate limits comes from `X-Forwarded-For` only when the direct peer is in `ASA_GOLF_TRUSTED_PROXIES`. It is read from the right, so a client cannot choose its own address. Run uvicorn with `--no-proxy-headers`, so this rule is the only one.
- **No CORS:** the dashboard calls the API from its server, never from the browser, so the API sends no CORS headers and browsers cannot read its responses from other sites.
- **Headers on every response:**
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY` and `Cross-Origin-Resource-Policy: same-origin`.
  - `Cache-Control: no-store`: responses depend on the caller's permissions.
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` on JSON.
  - An `X-Request-ID`.
- **API documentation:** `/api/v1/docs` and `/api/v1/openapi.json` hold no data. They are served locally and turned off in staging (`ASA_GOLF_API_DOCS`).

## Rate limiting and resource limits

Token buckets per user (authenticated routes) and per client address (unauthenticated requests and rejected tokens), in five classes. A request is refused with `429 rate_limited` and `Retry-After`. Limits, the connection pool and timeouts are configured in `docs/operations.md`; the design is in `docs/decisions/ADR-004-rate-limiting.md`. Staging refuses to start with rate limiting off.

## Logging and privacy

- **Format:** one JSON line per request on standard error: request id, method, route, status, duration, client address, and the viewer's Clerk user id.
- **Never logged:** tokens or the `Authorization` header, cookies, connection strings, database error messages (only their type), and exception messages (only the type and where it was raised).
- **Retention:** keep logs only as long as the host and university policy require. Client addresses and user ids are personal data.
- **OpenTelemetry:** FastAPI's built-in instrumentation exports nothing unless `OTEL_*` exporter variables are set. Do not set them without review: exported spans could contain request data.

## Data the API will never return

- **Competitor players:** no competitor player data. None is stored, and tests scan the responses for competitor names taken from the Clippd pages and from the 17 historical PDFs.
- **Held identities as players:** UC Davis results whose identity is held (Linette Jun, Alexandra Tomita) appear only in an event's `unresolved_entries`, marked `held`. They have no player id and are never in player lists, summaries or statistics, and a test checks every player and season response for their names.
- **Database details:** no connection details, credentials or stack traces.

## Known limitations

- **Clerk:** a development instance ("Development mode" badge, 100 users at most, Clerk's shared Google credentials). A production instance needs a domain the project owns.
- **Vercel Hobby:** the plan's terms allow "personal or non-commercial use"; the project manager has to confirm that this tool qualifies, or move to Pro. Deployment Protection covers only deployment URLs, not the production domains, so the API's own checks are what protect it.
- **Athletes:** athlete access stays off until the project manager approves what an athlete may see.
- **Rate limits** are kept in each instance's memory. With several instances each enforces its share (`ASA_GOLF_RATE_LIMIT_INSTANCES`); a shared store would be needed for exact global limits (ADR-004). On Vercel, instances start and stop on demand, so a limit applies per running instance.
- **Neon console:** the Data API and Neon Auth are still enabled there (their grants are revoked; re-checked 2026-12-24: no golf table is reachable through them, but Neon Auth would accept sign-ups that add rows to its own schema).
- **Everyone is an administrator** (since 2026-12-24, the project manager's temporary decision): today that only opens `/api/v1/admin/runtime` (read-only status, no secrets). Set the default roles back to `member` before adding anything administrative (`docs/deployment.md`, "Accounts and access").
- **Open registration:** every account reads the golf data, so the data is as private as the effort of creating an account. The development instance's `+clerk_test` addresses need no real email, which makes throwaway accounts easy; a Clerk production instance (a domain) removes that.
- **Read-only role password:** rotated on 2026-12-23. Rotate it again whenever someone who held it leaves, and after any suspected leak.
- **Repository:** it is public. It holds no secrets and no data beyond official public results, but it means every pushed mistake is public at once.
- **Branch protection:** `main` has none (repository settings; `docs/contributing.md`).
- **Defences:** there is no web application firewall and no bot protection beyond rate limits and Clerk's sign-up protections (CAPTCHA cannot be turned on in a development instance).
