# Runbook: Backup and Restore

Who: the database owner. Approval: none to take or verify a backup; the project manager's to restore over production.

## Backup strategy

Neon's Free plan keeps only **6 hours** of change history for point-in-time restore (`docs/hosting-comparison.md`). Anything older can only come back from a backup this project took. Three layers, all at no cost:

| Layer | Where it lives | Frequency | Retention | Depends on |
|---|---|---|---|---|
| Neon instant restore | Neon | Continuous | 6 hours | Neon |
| **Automated backup** (`.github/workflows/backup.yml`) | GitHub Actions artifacts, encrypted (AES-256) | Daily, 10:23 UTC; also on demand | 90 days (GitHub's maximum for a public repository) | GitHub; the passphrase (password manager) |
| Manual backup (below) | The database owner's machine, plus wherever the owner copies it | Before every migration or manual data change, and monthly | The owner keeps the last three at least | The owner |

The automated backup does not depend on anyone's computer: it dumps the database through a read-only role, restores the dump into an empty PostgreSQL 18.7 inside the job, compares revision, row counts and fingerprint with the manifest, and only then uploads it, encrypted. A failed run is emailed to the repository owner (as any failed scheduled workflow).

## Automated backups

### One-time set-up (repository owner)

1. **Secrets.** GitHub → the repository → Settings → Secrets and variables → Actions → New repository secret, twice:
   - `BACKUP_DATABASE_URL`: the backup role's connection string on Neon's **direct** host (no `-pooler`).
   - `BACKUP_PASSPHRASE`: a long random passphrase.

   Both were generated on 2026-12-24 and are in the owner's git-ignored `.env` (same names). With the GitHub CLI: `grep '^BACKUP_DATABASE_URL=' .env | cut -d= -f2- | gh secret set BACKUP_DATABASE_URL`, and the same for `BACKUP_PASSPHRASE`.
2. **Keep the passphrase in a password manager** (or another place that does not depend on one laptop). GitHub never shows a secret again, so without this copy no backup can be decrypted.
3. **Run it once:** Actions → "Database backup" → Run workflow. It must end green, with an artifact `asa-golf-backup-<stamp>`.

Until step 1 is done, every scheduled run fails at its first step with "Add the BACKUP_DATABASE_URL and BACKUP_PASSPHRASE repository secrets".

### The backup role

`asa_golf_backup` (created 2026-12-24) can read every table in `public`, including `alembic_version`, and nothing else: its sessions are read-only, it cannot create objects, it belongs to no other role, it cannot read Neon's own schemas, and it may hold 3 connections. A leaked backup credential can therefore read the data (which every signed-in user can already read) but not change or delete it. The SQL is in `docs/security.md`, "The backup role". A new table needs `GRANT SELECT ON <table> TO asa_golf_backup;` (`docs/runbooks/database-migrations.md`); until then the backup fails loudly with "permission denied", never silently without the table.

### Restore from an automated backup

1. Download the artifact: Actions → "Database backup" → a green run → Artifacts; or `gh run download <run id> --name asa-golf-backup-<stamp>`. The download is a zip holding `asa-golf-backup-<stamp>.tar.gpg`.
2. Decrypt and unpack (GnuPG 2.4 or later; `brew install gnupg` on macOS), typing the passphrase when asked:

   ```
   gpg --decrypt asa-golf-backup-<stamp>.tar.gpg | tar -xf -
   ```

   This gives the three files of a manual backup (dump, schema, manifest).
3. Verify into a scratch database, then restore, exactly as for a manual backup (below).

### Limits

- **Inactivity:** GitHub disables scheduled workflows in a public repository after 60 days without activity in it. Re-enable it under Actions → "Database backup" → "Enable workflow" (the same for "Uptime monitor"). Any push counts as activity.
- **Retention:** 90 days at most. For a longer history, download a backup each quarter and keep it with the manual backups.
- **Artifacts are visible** to any signed-in GitHub user, because the repository is public. That is why only the encrypted file is uploaded; never upload anything else from these workflows.
- **GitHub scheduling** is best effort: a run may start late, or rarely be skipped, under load.

## Take a backup

Needs PostgreSQL 18 client tools (`brew install postgresql@18` on macOS; it is keg-only, so set `PG_BIN=/opt/homebrew/opt/postgresql@18/bin`). Use the owner's **direct** connection string (Neon host without `-pooler`), as Neon advises for `pg_dump`:

```
DATABASE_URL='<owner URL, direct host>' PG_BIN=/opt/homebrew/opt/postgresql@18/bin \
  uv run python scripts/backup_database.py backup ~/asa-golf-backups/neon
```

It writes three files, readable by you only:
- **`asa_golf_public_<stamp>.dump`:** all tables, data, indexes and privileges.
- **`asa_golf_schema_<stamp>.sql`:** a schema-only dump.
- **`manifest_<stamp>.json`:** checksums, the Alembic revision, row counts and the dataset fingerprint (`asa_golf.loads.dataset_fingerprint`). The script reads the fingerprint before and after the dump, and warns if the data changed meanwhile.

**Never put backups in the repository** (it is public). Keep them outside it, and copy the folder to storage the university approves (a project manager decision). Keep at least the last three.

## Verify a backup (do this every time)

Restore it into an **empty scratch database** on PostgreSQL 18 (any local server; never Neon), then compare with its manifest:

```
createdb asa_golf_restore_test            # with the local server's tools
uv run python scripts/backup_database.py verify ~/asa-golf-backups/neon/manifest_<stamp>.json \
  'postgresql+psycopg://postgres:<password>@127.0.0.1:5432/asa_golf_restore_test'
dropdb asa_golf_restore_test
```

It checks the files' checksums, restores without owners or privileges, and requires the same revision, row counts and content fingerprint. It refuses a database that is not empty or whose name lacks `restore` or `test`.

## Restore

Restoring over production replaces the data: only with the project manager's approval, and after taking (and verifying) a backup of the current state too.

**Within 6 hours of the mistake:** Neon's instant restore (console: Branches → Restore). It is the simplest option; follow Neon's documentation.

**From a backup** (keeps owners and privileges):
1. Make sure the roles named in the dump exist: `neondb_owner`, `asa_golf_api_readonly` (`docs/security.md`), and on Neon its own roles.
2. Restore into a new, empty database or a new Neon branch, not over the old one. Keep the target's own `public` schema and restore everything else in one transaction:

   ```
   pg_restore --list asa_golf_public_<stamp>.dump | grep -v ' SCHEMA - public ' > restore.list
   pg_restore --exit-on-error --single-transaction --use-list restore.list --dbname <target> asa_golf_public_<stamp>.dump
   ```

3. Verify:
   - `uv run alembic current` shows the revision in the manifest.
   - The row counts and fingerprint match the manifest (the `verify` command's checks, or `scripts/backup_database.py` as a guide).
   - The read-only role's privileges pass the verification query in `docs/security.md`.
4. Point `DATABASE_URL` and `ASA_GOLF_API_DATABASE_URL` at the restored database. Check the API (`/api/v1/readyz`, `/api/v1/dataset`), then run a loader once so the load history records the restore.

## Record of backups taken

| When (UTC) | Revision | Rows | Fingerprint | Verified |
|---|---|---|---|---|
| 2026-12-21 10:07 (before migration `c364d60a1537`) | `37671f2ff250` | 2,175 | `99b77c01…` | Restored into PostgreSQL 18.7. Row counts, indexes (38), the read-only role's privileges and the fingerprint matched Neon. Then the migration was rehearsed on that copy |
| 2026-12-21 10:20 (after the migration) | `c364d60a1537` | 2,175 | `99b77c01…` | Restored and verified on 2026-12-21, and again with `verify` on 2026-12-22 and 2026-12-23 |
| 2026-12-23 19:29 (Sprint 6 closure) | `c364d60a1537` | 2,175 | `99b77c01…` | Restored with `verify` into PostgreSQL 18.7 on 2026-12-23: revision, row counts in 22 tables and fingerprint matched |

| 2026-12-24 18:05 (Sprint 8, first backup through `asa_golf_backup`) | `c364d60a1537` | 2,175 | `99b77c01…` | Restored with `verify` into PostgreSQL 18.7 (revision, row counts in 22 tables and fingerprint matched); then encrypted exactly as the workflow does, decrypted again, and restored and verified a second time from the decrypted copy. A wrong passphrase was refused |

The first three are kept outside the repository by the database owner (`~/asa-golf-backups/neon` on the development machine). The 2026-12-24 test backup was a rehearsal of the automated workflow and was deleted afterwards; the automated backups start once the secrets are set.

Note: in the first verification the fingerprint differed until the session time zone was UTC. Its timestamps depended on the session's time zone; fixed in Sprint 6 (`fix(loads)`), so fingerprints now match from any client.
