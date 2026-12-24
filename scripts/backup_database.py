"""Back up the database with pg_dump, and prove a backup can be restored. Run by the database owner, or by the scheduled
backup workflow (.github/workflows/backup.yml).

    uv run --env-file .env python scripts/backup_database.py backup ~/asa-golf-backups/neon
    uv run python scripts/backup_database.py verify ~/asa-golf-backups/neon/manifest_<stamp>.json postgresql+psycopg://...

backup: reads DATABASE_URL (use Neon's direct host, without -pooler, as Neon advises for pg_dump): the owner, or the
  read-only backup role (asa_golf_backup, docs/runbooks/backup-and-restore.md). Writes, readable by the owner only and
  never into the repository:
  - asa_golf_public_<stamp>.dump: custom-format dump of the public schema (tables, data, indexes, privileges)
  - asa_golf_schema_<stamp>.sql: schema-only dump of the same schema, as plain SQL for reading
  - manifest_<stamp>.json: tool versions, sha256 checksums, the Alembic revision, row counts and the dataset
    fingerprint (asa_golf.loads), taken before the dump and checked again after it
verify: restores the dump into an empty scratch database (its name must contain "restore" or "test"; never Neon),
  without owners or privileges, and checks the checksums, row counts and fingerprint against the manifest.

Credentials reach pg_dump and pg_restore through PG* environment variables, never the command line. pg_dump must be
the same major version as the server (18): set PG_BIN to its directory if it is not on PATH.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from asa_golf.loads import dataset_fingerprint


def tool(name: str) -> str:
    found = shutil.which(name, path=os.environ.get("PG_BIN")) or shutil.which(name)
    if found is None:
        raise SystemExit(f"{name} not found: install PostgreSQL 18 client tools or set PG_BIN")
    return found


def libpq_env(url: str) -> dict[str, str]:
    parsed = make_url(url)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    env.update(PGHOST=parsed.host or "", PGPORT=str(parsed.port or 5432), PGUSER=parsed.username or "",
               PGPASSWORD=parsed.password or "", PGDATABASE=parsed.database or "", PGCONNECT_TIMEOUT="20")
    for key, name in (("sslmode", "PGSSLMODE"), ("channel_binding", "PGCHANNELBINDING")):
        value = parsed.query.get(key)
        if value:
            env[name] = value if isinstance(value, str) else value[0]
    return env


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(engine: Engine) -> dict:
    """The revision, row counts and content fingerprint, read in one read-only transaction."""
    with Session(engine) as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        tables = [row[0] for row in session.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"))]
        state = {
            "alembic_revision": session.scalar(text("SELECT version_num FROM alembic_version"))
            if "alembic_version" in tables else None,
            "row_counts": {t: session.scalar(text(f'SELECT count(*) FROM "{t}"')) for t in tables},
            "dataset_fingerprint": dataset_fingerprint(session),
        }
        session.rollback()
    return state


def backup(out: Path) -> None:
    url = os.environ["DATABASE_URL"]
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.umask(0o077)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump, schema = out / f"asa_golf_public_{stamp}.dump", out / f"asa_golf_schema_{stamp}.sql"
    engine = create_engine(url)
    with engine.connect() as connection:
        server = connection.scalar(text("SHOW server_version"))
    before = snapshot(engine)
    env = libpq_env(url)
    subprocess.run([tool("pg_dump"), "--format=custom", "--compress=9", "--schema=public", "--file", str(dump)],
                   env=env, check=True)
    # Only `public`: Neon's own schemas (neon_auth, auth, pgrst) are not ours, and the backup role cannot lock them.
    subprocess.run([tool("pg_dump"), "--schema-only", "--schema=public", "--file", str(schema)], env=env, check=True)
    unchanged = snapshot(engine)["dataset_fingerprint"] == before["dataset_fingerprint"]
    engine.dispose()
    manifest = {
        "taken_at_utc": stamp, "server_version": server,
        "pg_dump_version": subprocess.run([tool("pg_dump"), "--version"], capture_output=True, text=True,
                                          check=True).stdout.strip(),
        **before, "fingerprint_unchanged_during_dump": unchanged,
        "files": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in (dump, schema)},
    }
    path = out / f"manifest_{stamp}.json"
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"wrote {dump.name}, {schema.name} and {path.name}: revision {manifest['alembic_revision']}, "
          f"{sum(manifest['row_counts'].values())} rows, fingerprint {manifest['dataset_fingerprint'][:16]}…"
          + ("" if unchanged else " (WARNING: the data changed during the dump; take it again)"))


def verify(manifest_path: Path, scratch_url: str) -> None:
    parsed = make_url(scratch_url)
    if not any(word in (parsed.database or "") for word in ("restore", "test")) or "neon.tech" in (parsed.host or ""):
        raise SystemExit("refusing: the scratch database name must contain 'restore' or 'test', and it must not be Neon")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dump = manifest_path.parent / next(name for name in manifest["files"] if name.endswith(".dump"))
    for name, expected in manifest["files"].items():
        if sha256(manifest_path.parent / name) != expected["sha256"]:
            raise SystemExit(f"checksum mismatch: {name}")
    engine = create_engine(scratch_url)
    with engine.connect() as connection:
        if connection.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")):
            raise SystemExit("refusing: the scratch database is not empty")
    env = libpq_env(scratch_url)
    listing = subprocess.run([tool("pg_restore"), "--list", str(dump)], capture_output=True, text=True, check=True).stdout
    # Keep the scratch database's own public schema; restore everything else.
    entries = "".join(line + "\n" for line in listing.splitlines() if " SCHEMA - public " not in line)
    list_file = manifest_path.parent / f".restore-list-{os.getpid()}"
    list_file.write_text(entries, encoding="utf-8")
    try:
        subprocess.run([tool("pg_restore"), "--exit-on-error", "--single-transaction", "--no-owner", "--no-acl",
                        "--use-list", str(list_file), "--dbname", parsed.database or "", str(dump)], env=env, check=True)
    finally:
        list_file.unlink(missing_ok=True)
    restored = snapshot(engine)
    engine.dispose()
    problems = [key for key in ("alembic_revision", "row_counts", "dataset_fingerprint") if restored[key] != manifest[key]]
    if problems:
        raise SystemExit(f"the restored copy differs from the manifest: {', '.join(problems)}")
    print(f"restore verified: revision {restored['alembic_revision']}, {sum(restored['row_counts'].values())} rows in "
          f"{len(restored['row_counts'])} tables, fingerprint {restored['dataset_fingerprint'][:16]}… as in the manifest")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup", help="dump DATABASE_URL into OUTDIR").add_argument("outdir", type=Path)
    check = commands.add_parser("verify", help="restore a backup into an empty scratch database and compare")
    check.add_argument("manifest", type=Path)
    check.add_argument("scratch_url")
    args = parser.parse_args(argv)
    if args.command == "backup":
        backup(args.outdir.expanduser())
    else:
        verify(args.manifest.expanduser(), args.scratch_url)


if __name__ == "__main__":
    sys.exit(main())
