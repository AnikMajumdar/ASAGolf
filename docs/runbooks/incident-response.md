# Runbook: Incident Response

For anything that could expose data, damage data, or take the service down. Speed matters more than polish: contain first, then investigate, then tell the project manager.

## Severity

| Level | Examples | Response |
|---|---|---|
| High | A credential leaked; someone read data they should not; data changed unexpectedly | Immediately: contain, rotate, notify the project manager the same day |
| Medium | Production down (the uptime monitor's email); a provider allowance near exhaustion; repeated suspicious `401`/`429` from one address; a failed backup | Within a working day |
| Low | A single failed load; a flaky test | Normal work |

## Outage: diagnose and recover

The uptime monitor's email names the failed check (Actions → "Uptime monitor" → the failed run). Confirm by hand, then follow the first row that matches:

```
curl -s -o /dev/null -w '%{http_code}\n' https://asa-golf-dashboard.vercel.app/sign-in     # 200
curl -s https://asa-golf-api.vercel.app/api/v1/livez                                    # {"status":"ok"}
curl -s https://asa-golf-api.vercel.app/api/v1/readyz                                   # {"status":"ready"}
curl -s https://asa-golf-api.vercel.app/api/v1/seasons                                  # 401 not_authenticated
```

| What fails | Likely cause | Check | Recover |
|---|---|---|---|
| Dashboard and API both | Vercel incident, or the Hobby account paused (usage limit) | https://www.vercel-status.com; Vercel dashboard → Usage, and email from Vercel | Wait for Vercel; if paused for usage, follow `docs/operations.md`, "Quota safety plan" |
| Dashboard only | A bad dashboard release, or its Clerk keys | `npx vercel ls` and `npx vercel logs` in `frontend/`; did a deployment just happen? | `npx vercel rollback` in `frontend/` (`docs/deployment.md`, "Rollback") |
| `/livez` | A bad API release, or a start-up refusal (a variable is invalid) | `npx vercel logs` at the repository root: the start-up error names the variable | Roll back the API, or fix the variable and redeploy |
| `/readyz` only (`503 not_ready`) | Neon: suspended for quota (`402`), an incident, or a changed password | https://neonstatus.com; Neon console → the project's usage; the API's log line `database_error` (type only) | Quota: see "Quota safety plan". Password: set `ASA_GOLF_API_DATABASE_URL` again and redeploy (`docs/security.md`, "Password rotation") |
| `/seasons` without a token is not `401` | Authentication misconfigured | The API's variables (`docs/deployment.md`, "Configuration on Vercel") | Take the API offline at once if it serves data without a token (below), then roll back |
| Clerk keys (JWKS) | A Clerk incident: nobody can sign in; the API answers `503 authentication_unavailable` | https://status.clerk.com | Wait; nothing in ASA Golf needs changing |

After recovery, run the monitor once by hand (Actions → "Uptime monitor" → Run workflow) and the production checks in `docs/deployment.md`, "Verify production".

## Contain

- **Take the deployment offline** if data may be exposed: remove the production domains from both Vercel projects, or delete the deployments (`docs/deployment.md`, "Rollback"). Never "fix" an incident by disabling authentication.
- **Rotate a leaked secret first**, before cleaning up:
  - Neon role: reset its password in the console (or with SQL as in `docs/security.md`, "Password rotation"), then update the API's Vercel variable `ASA_GOLF_API_DATABASE_URL`, redeploy, and update local `.env`.
  - Clerk: roll the secret key in the Clerk dashboard, then update `CLERK_SECRET_KEY` in the dashboard's Vercel project and redeploy.
  - Vercel: remove the CLI's login (`npx vercel logout`) and revoke tokens in the account settings.
  - GitHub token: revoke it.
- **Remove a person's access** in Clerk: ban or delete the user (every account reads the golf data through the default role, so removing a role only takes away what that role added, such as `admin`). Banning stops new sessions; tokens already issued expire within 60 s.

## Investigate

- **Logs:** search by `viewer` (the Clerk user id), `client` (address) or `request_id`. Responses carry the request id, so a user's report can be matched to log lines.
- **Data changes:**
  - `python -m asa_golf.loads` shows every load with its outcome; a load that reports `drift` found a change made outside the loaders.
  - Compare the current fingerprint with the latest backup's manifest (`scripts/backup_database.py`).
- **Privileges:** run the verification queries in `docs/security.md` for the read-only role and the Data API roles.

## Recover

- **Data:**
  - Within 6 hours: Neon's instant restore.
  - Otherwise: the latest verified backup (`docs/runbooks/backup-and-restore.md`); then re-run the loaders.
- **Code:** revert the release (`docs/deployment.md`, "Rollback").

## Afterwards

Write a short note (what happened, impact, cause, fix, what prevents it next time) in the pull request or issue that fixes it, and update the affected document.

A secret that was pushed to this public repository must be treated as compromised even after removal. Rewriting history does not undo the exposure, and the repository's rules forbid force-pushing.
