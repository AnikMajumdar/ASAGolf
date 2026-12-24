# Runbook: Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Dashboard: "API unavailable" | The API is not running, is on another port, or (staging) is waking from sleep | Start it, or set `ASA_GOLF_API_URL`; on a sleeping free host, wait a minute and reload |
| `403 local_only` | Local environment, request not from this machine (or a non-loopback `Host`) | Use `127.0.0.1`/`localhost`; the guard cannot be turned off locally |
| `400 invalid_host` | Staging, `Host` not in `ASA_GOLF_ALLOWED_HOSTS` | Add the exact host name |
| `401 not_authenticated` / `invalid_token` | No token; expired; wrong issuer, audience or `azp`; token lifetime above the maximum | Compare the token's claims with `docs/security.md`; check the Clerk template's lifetime (60 s) |
| `403 forbidden` "no role" | The Clerk user has no role in public metadata | Add `{"roles": ["coach"]}` (or analyst) in Clerk |
| `403 forbidden` "athlete access … not enabled" | Athlete account; the policy is not approved | Expected |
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
