# Runbook: Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Dashboard: "API unavailable" | The API is not running or is on another port (locally); deployed, it did not answer within `ASA_GOLF_API_TIMEOUT_MS` (15 s) | Locally: start it, or set `ASA_GOLF_API_URL`. Deployed: `curl https://asa-golf-api.vercel.app/api/v1/readyz`, then the API's logs (`vercel logs` in the repository root) |
| `403 local_only` | Local environment, request not from this machine (or a non-loopback `Host`) | Use `127.0.0.1`/`localhost`; the guard cannot be turned off locally |
| `400 invalid_host` | Staging, `Host` not in `ASA_GOLF_ALLOWED_HOSTS` (nor, on Vercel with `ASA_GOLF_ALLOW_VERCEL_HOSTS`, one of the deployment's own host names) | Add the exact host name, e.g. a custom domain |
| Deployed dashboard: every page "Your session has ended" or `401 invalid_token` in the API's logs | `ASA_GOLF_OIDC_AUTHORIZED_PARTIES` is set (the dashboard's tokens have no `azp`), the issuer differs from the tokens' `iss`, or the template is not `asa-golf-api` | Compare with `docs/security.md`, "Clerk set-up"; unset authorized parties; redeploy after changing variables |
| Deployed dashboard: "Sign-in is not configured" | `ASA_GOLF_DASHBOARD_AUTH=clerk` without `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` or `CLERK_SECRET_KEY` | Set both in the dashboard's Vercel project, then redeploy (the publishable key is built into the page code) |
| Signed-in page "No access" for an ordinary account | The API's default role is off (`ASA_GOLF_OIDC_DEFAULT_ROLE` missing in the API's Vercel project), so accounts without a role in Clerk read nothing | Set `ASA_GOLF_OIDC_DEFAULT_ROLE=member` and redeploy the API (`docs/deployment.md`) |
| Preview deployment answers with Vercel's login page | Vercel Authentication protects deployment URLs | Use `npx vercel curl <url>`, or test the production domain |
| `401 not_authenticated` / `invalid_token` | No token; expired; wrong issuer, audience or `azp`; token lifetime above the maximum | Compare the token's claims with `docs/security.md`; check the Clerk template's lifetime (60 s) |
| `403 forbidden` "no role" | As above: the default role is off | As above |
| `403 forbidden` "athlete access … not enabled" | An athlete account while the default role is off | Turn the default role on (as above) |
| `403 forbidden` on `/admin/runtime` | The account is not an `admin` | Expected for members once the default roles are back to `member` (today every account is an admin); admins are then set in Clerk (`docs/deployment.md`, "Accounts and access") |
| `429 rate_limited` | Limit reached; `Retry-After` gives the wait | Wait; if a real user hits it in normal use, review the limits (`docs/operations.md`) |
| `503 authentication_unavailable` | Clerk's keys could not be fetched | Check `ASA_GOLF_OIDC_JWKS_URL` and the network |
| `503 database_busy` | All pool connections in use for 10 s | Check `/api/v1/admin/runtime`; see `docs/operations.md`, "Scaling" |
| `503 database_unavailable` | Database unreachable or a query failed | Check Neon's status and the project's usage (a suspended Free project returns `402`); the log line has the error type and request id |
| `503 database_not_configured` | No `ASA_GOLF_API_DATABASE_URL` (or, locally, `DATABASE_URL`) | Set it |
| API refuses to start | A setting is invalid or unsafe; the message names it | Fix that variable (`docs/operations.md`) |
| "too many connections for role" in PostgreSQL logs | More than 10 connections for the read-only role | Lower the pool per instance (instances × (pool + overflow) under 10) |
| Loader: "another load is running" | A load holds the lock, or a crashed one left `running` | Wait; `python -m asa_golf.loads --resolve-interrupted` once nothing runs |
| CI: "The dashboard's API types match the API contract" fails | Routes or models changed without regenerating | `scripts/export_openapi.py`, then `npm run gen:api`, then commit |
| CI: secret scan fails | A credential-like string was committed | If real: rotate it first (`docs/runbooks/incident-response.md`). If not: change the test value, or narrowly allowlist it in `.gitleaks.toml` with a reason |
| CI: coverage below the gate | New code without tests | Add tests for the behaviour; do not lower the gate |
| `source .env` does nothing | The URL contains `&` | Use `uv run --env-file .env …` |
| Email: "Uptime monitor" failed | A check failed after retries | `docs/runbooks/incident-response.md`, "Outage" |
| Email: "Database backup" failed at "The backup secrets are configured" | The repository secrets are missing | `docs/runbooks/backup-and-restore.md`, "One-time set-up" |
| "Database backup" failed: `permission denied for table …` | A new table without a grant to the backup role | `GRANT SELECT ON <table> TO asa_golf_backup;` as the owner |
| "Database backup" failed at the restore check | The data changed during the dump, or the dump is broken | Run it again; if it fails twice, take a manual backup and investigate |
| A scheduled workflow stopped running | GitHub disabled it after 60 days without repository activity | Actions → the workflow → "Enable workflow" |
| New sign-ups fail with a user-limit error | The Clerk development instance's 100 users | Delete unused accounts in Clerk; plan the production instance |
