# Runbook: Backup and Restore

Who: the database owner. Approval: none to take or verify a backup; the project manager's to restore over production.

## Why our own backups

Neon's Free plan keeps only **6 hours** of change history for point-in-time restore (`docs/hosting-comparison.md`). Anything older can only come back from a backup this project took. Take one before every migration, every manual data change, and at least monthly.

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

All three are kept outside the repository by the database owner (`~/asa-golf-backups/neon` on the development machine).

Note: in the first verification the fingerprint differed until the session time zone was UTC. Its timestamps depended on the session's time zone; fixed in Sprint 6 (`fix(loads)`), so fingerprints now match from any client.
