# Runbook: Incident Response

For anything that could expose data, damage data, or take the service down. Speed matters more than polish: contain first, then investigate, then tell the project manager.

## Severity

| Level | Examples | Response |
|---|---|---|
| High | A credential leaked; someone read data they should not; data changed unexpectedly | Immediately: contain, rotate, notify the project manager the same day |
| Medium | Staging down; a provider allowance near exhaustion; repeated suspicious `401`/`429` from one address | Within a working day |
| Low | A single failed load; a flaky test | Normal work |

## Contain

- **Take staging offline** (suspend the service on the host) if data may be exposed. Never "fix" an incident by disabling authentication.
- **Rotate a leaked secret first**, before cleaning up:
  - Neon role: reset its password in the console, then update the host's secret store and local `.env`.
  - Clerk: roll the key.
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
