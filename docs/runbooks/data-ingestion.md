# Runbook: Data Ingestion

Who: the database owner (`DATABASE_URL`). The API never writes. Clippd collection stays **paused**: only saved pages are parsed, and no new pages are fetched until Clippd gives written permission or API access (`docs/clippd-access.md`).

## Rules every load follows

- **One at a time.** A second loader stops at once with "another load is running" (an advisory lock on PostgreSQL), and records nothing.
- **Recorded.** Every run (except a dry run) is a `data_load` row: `running`, then `succeeded`, `partial` (some sources skipped, e.g. pending review) or `failed` with the error.
  - **Changed or not:** a content fingerprint decides whether the data changed. An identical reload is `changed=false` and does not move the API's `data_version`.
  - **Stopped loaders:** a loader that died leaves its row `running`; the next load (or `python -m asa_golf.loads --resolve-interrupted`) records it as `failed` (interrupted).
- **All or nothing.** The data of one run commits in one transaction with its success record; a failure rolls the data back and is recorded.
- **Provenance:** every row points to a `source_document` (source, URL, local path, sha256), and identical files are registered once.
- **Idempotent:** loading the same files again changes nothing. Duplicates are refused by natural keys (tournament id, event slug, season label, player name, sha256).
- **Validated before writing:**
  - Pydantic checks hole counts, pars and yards, strokes 1 to 20, and round and team totals (`asa_golf/schemas.py`).
  - Rosters must use canonical names (`data/roster/`).
  - Historical records are re-validated, and loaded only under the decisions in `data/historical/review_decisions.json`.

## Commands

```
uv run --env-file .env python -m asa_golf.historical.load --dry-run   # validate and roll back; not recorded
uv run --env-file .env python -m asa_golf.historical.load             # the 17 official-PDF events
uv run --env-file .env python -m asa_golf.ingest --roster data/roster/ucdavis_womens_golf_2024-25.json \
    data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
uv run --env-file .env python -m asa_golf.loads --recent 10           # the load history, with error text
```

After a load:
1. Check the last row: `status` and `changed` (`python -m asa_golf.loads`).
2. Check `/api/v1/dataset` (`version_basis: load_history`).
3. Run the load once more and confirm it records `changed=false`.

## Adding data from a new official source

1. Confirm the source is allowed (`docs/data-sources.md`, source register). Official UC Davis pages and the official result PDFs they link are the fallback while Clippd is unavailable. They never license inferring missing statistics.
2. Save the source files under `data/raw/...` and record where and when each was retrieved; they are committed as provenance.
3. Add or update the season's roster file from the official roster page (canonical names; aliases only in `data/roster/aliases.json` with evidence).
4. Parse into reviewable records, and review anything that fails validation. Nothing is corrected silently; discrepancies are recorded (`docs/historical-round-totals.md`).
5. Load on a local PostgreSQL copy first, run the tests, then load on Neon after a backup.

## When a load fails

- **`failed` with an error:** the data were rolled back. Fix the cause (usually a validation message naming the record) and run again.
- **"another load is running":** wait, or check `python -m asa_golf.loads` for a `running` row from a process that no longer exists; the next load resolves it.
- **`LoadHistoryMissing`:** apply the migrations first (`docs/runbooks/database-migrations.md`).
- **The data changed outside a loader** (a manual fix): the next load records `drift` and the change. Run any loader once after a manual change.

## Correcting data

When someone reports a wrong figure (the dashboard shows a reference number with every error; ask for the page and the event):

1. **Check the source first.** Open the event's source document (`source_document`: URL, saved file, SHA-256) and compare. ASA Golf shows what the official source prints; if the source itself is wrong, the value stays as printed and the discrepancy is recorded (`docs/historical-round-totals.md`, `docs/data-sources.md`, "Known Source Discrepancies"), never silently corrected.
2. **If ASA Golf differs from the source,** fix the cause, never the row by hand:
   - a parsing or validation bug: fix the code with a test, then reload the event;
   - a decision about how to read a source (a held name, a printed discrepancy): change `data/historical/review_decisions.json` (decided by the project manager, with its justification), then run the loader again; it updates rows in place;
   - a wrong roster identity: fix `data/roster/` with evidence (aliases only with a source).
3. **Take a backup before any change on Neon** (`docs/runbooks/backup-and-restore.md`), and load on a local copy first.
4. **Remove an event entirely** only with the project manager's approval: `docs/deployment.md`, "Rollback", "Data loads".
5. **Verify:** the load is recorded (`python -m asa_golf.loads`), `/api/v1/dataset` shows the new data version, and the page shows the corrected value.
6. **If a manual SQL fix was unavoidable,** run a loader once afterwards so the load history records the change as drift.
