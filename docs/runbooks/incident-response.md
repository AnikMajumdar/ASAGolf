# Runbook: Incident Response

For anything that could expose data, damage data, or take the service down. Speed matters more than polish: contain first, then investigate, then tell the project manager.

## Severity

| Level | Examples | Response |
|---|---|---|
| High | A credential leaked; someone read data they should not; data changed unexpectedly | Immediately: contain, rotate, notify the project manager the same day |
| Medium | Staging down; a provider allowance near exhaustion; repeated suspicious `401`/`429` from one address | Within a working day |
| Low | A single failed load; a flaky test | Normal work |

## Contain

- **Take the deployment offline** if data may be exposed: remove the production domains from both Vercel projects, or delete the deployments (`docs/deployment.md`, "Rollback"). Never "fix" an incident by disabling authentication.
- **Rotate a leaked secret first**, before cleaning up:
  - Neon role: reset its password in the console (or with SQL as in `docs/security.md`, "Password rotation"), then update the API's Vercel variable `ASA_GOLF_API_DATABASE_URL`, redeploy, and update local `.env`.
  - Clerk: roll the secret key in the Clerk dashboard, then update `CLERK_SECRET_KEY` in the dashboard's Vercel project and redeploy.
  - Vercel: remove the CLI's login (`npx vercel logout`) and revoke tokens in the account settings.
  - GitHub token: revoke it.
- **Remove a person's access** in Clerk: remove the role, or ban or delete the user. Removing the role takes effect within one token lifetime (60 s); banning stops new sessions.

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
