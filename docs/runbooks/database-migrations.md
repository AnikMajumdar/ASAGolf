# Runbook: Database Migrations

Who: a developer writes the migration; the database owner applies it, after the project manager approves. Never test a downgrade on production.

## Write one

1. Change the models in `src/asa_golf/models.py`.
2. `DATABASE_URL=<a local PostgreSQL 18 database> uv run alembic revision --autogenerate -m "short description"`, then read and edit the generated file in `alembic/versions/`:
   - **Additive where possible:** new tables and nullable columns.
   - **A real `downgrade()`.**
   - **A docstring** saying what changes and what a downgrade loses.
3. **Grants:** if it adds a table the API reads, add the table to the `GRANT SELECT` list in `docs/security.md`. `tests/test_api_security.py` fails until you do. Every new table also needs `GRANT SELECT ON <table> TO asa_golf_backup;` after the migration, or the daily backup fails (on purpose) with "permission denied".
4. **CI** applies every migration to an empty PostgreSQL 18.7, checks the models match (`alembic check`), downgrades to empty, and upgrades again. It also checks there is one head and that the SQL renders offline.
5. Describe in the pull request what changes for the data and how to roll back (`docs/deployment.md`, "Rollback").

## Apply one to Neon

1. **Read-only checks:** `uv run --env-file .env alembic current` and `alembic check`.
2. **Back up and verify** (`docs/runbooks/backup-and-restore.md`).
3. **Review the SQL:** `uv run alembic upgrade <current>:<target> --sql`.
4. **Rehearse on the restored copy**, with the owner's role as on Neon: upgrade, then `alembic check`, then the grant. Check:
   - The privileges are as `docs/security.md` documents.
   - The fingerprint and row counts are unchanged.
   - The API answers through the read-only role.
   - A downgrade and upgrade work.
5. **Apply** with the owner's **direct** URL (Neon host without `-pooler`): `uv run alembic upgrade head`, then `alembic check`.
6. **Grant** the read-only role SELECT on new tables.
7. **Verify on Neon:** `alembic current`; the fingerprint and row counts are unchanged (`scripts/backup_database.py backup` records both); the privilege query in `docs/security.md`; `/api/v1/readyz` and a few routes through the read-only role.
8. **Back up again**, and record the migration below.

## Record

| Revision | Applied (UTC) | By | Notes |
|---|---|---|---|
| `8007b6d10455` initial schema | November 2026 (before this log) | Owner | |
| `237f7fc627f8` team results | 2026-12-18 | Owner | Backfill run afterwards |
| `37671f2ff250` historical round totals | 2026-12-18 | Owner | |
| `c364d60a1537` load history and lookup indexes | 2026-12-21 10:19 | Owner (Sprint 6) | Verified backup first. Rehearsed on a restored copy (upgrade, check, grant, privileges, unchanged fingerprint, loads, downgrade and upgrade). In the same transaction window, revoked the Neon Data API's grants (`docs/security.md`). Then: `GRANT SELECT ON data_load TO asa_golf_api_readonly`. Verified on Neon: revision `c364d60a1537`; fingerprint `99b77c01…` and all 21 tables' row counts unchanged; `data_load` empty; read-only role reads 21 of 22 tables, writes none; 21 of 21 routes answer through it |
