"""Load history and the dataset's content fingerprint.

Every loader run except a dry run is recorded in `data_load`:
- The `running` row is written first, through its own connection.
- The final status commits in the same transaction as the data, so a recorded success always matches the data.
- A failure is recorded through a separate connection after the data changes have rolled back.

Only one load runs at a time: on PostgreSQL a transaction-level advisory lock is held for the whole load on a dedicated
connection (this also works through Neon's PgBouncer, because the lock's transaction stays open). A second loader stops
with LoadInProgress. A loader process that dies leaves its row `running`; the next load, which holds the lock and so
knows nothing else is running, records such rows as `failed` (interrupted). `python -m asa_golf.loads` lists the load
history, including error text, which the API never serves.

A load has `changed` the data when the fingerprint after it differs from the last recorded version, or, before
any history exists, from the content found before the load. The fingerprint covers every data table by content
only. It leaves out `source_document.ingested_at` and the ids of round scores, which a full ingest recreates, so
an identical reload is never a change. A data change made outside a loader (for example a manual delete) shows up
as `drift` at the next load, and that load records the change.
"""

import argparse
import hashlib
import json
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Table, create_engine, func, insert, inspect, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .models import Base, DataLoad, RoundScore

LOADERS = ("clippd", "clippd_backfill", "historical")
SUCCESSFUL = ("succeeded", "partial")
NOT_FINGERPRINTED = frozenset({DataLoad.__tablename__})
LEFT_OUT = {"source_document": {"ingested_at"}, "round_score": {"id"}}


LOCK_KEY = 0x41534147  # "ASAG": the advisory lock that makes loads exclusive
INTERRUPTED = "interrupted: the loader stopped before recording an outcome"


class LoadHistoryMissing(RuntimeError):
    """The data_load table does not exist yet."""


class LoadInProgress(RuntimeError):
    """Another load holds the load lock."""


@dataclass(frozen=True)
class LoadOutcome:
    """What a loader's work reports: the sources it was given, how many it loaded, and one entry per source."""

    sources_total: int
    sources_loaded: int
    detail: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class LoadResult:
    load_id: int | None  # None for a dry run, which is not recorded
    status: str
    changed: bool
    fingerprint: str
    outcome: LoadOutcome


def _plain(value: Any) -> Any:
    """A JSON value that does not depend on the connection. PostgreSQL returns timestamps in the session's TimeZone
    and SQLite returns naive UTC, so every timestamp is rendered in UTC: the same data always has the same
    fingerprint, whichever client, server or restored copy computes it."""
    if isinstance(value, datetime):
        utc = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return utc.isoformat()
    return value.isoformat() if isinstance(value, date) else value


def _rows(session: Session, table: Table) -> list[str]:
    if table.name == "hole_score":
        # Identify each hole by its round's natural key, because a full ingest recreates round_score ids.
        rounds = RoundScore.__table__
        columns = [rounds.c.tournament_id, rounds.c.player_id, rounds.c.round_number,
                   *(c for c in table.c if c.name != "round_score_id")]
        stmt = select(*columns).join(rounds, rounds.c.id == table.c.round_score_id)
    else:
        stmt = select(*(c for c in table.c if c.name not in LEFT_OUT.get(table.name, set())))
    return sorted(json.dumps([_plain(v) for v in row], separators=(",", ":"), default=str)
                  for row in session.execute(stmt))


def dataset_fingerprint(session: Session) -> str:
    """sha256 of the content of every data table, independent of row order."""
    digest = hashlib.sha256()
    for table in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
        if table.name in NOT_FINGERPRINTED:
            continue
        rows = _rows(session, table)
        digest.update(f"{table.name}:{len(rows)}\n".encode())
        for row in rows:
            digest.update(row.encode() + b"\n")
    return digest.hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _error_text(exc: BaseException) -> str:
    """The exception type, plus its first line unless it is a database error (those can name hosts or users)."""
    name = type(exc).__name__
    message = "" if isinstance(exc, SQLAlchemyError) else (str(exc).splitlines() or [""])[0]
    return f"{name}: {message}"[:400] if message else name


def last_recorded_fingerprint(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return connection.scalar(select(DataLoad.dataset_fingerprint).where(DataLoad.status.in_(SUCCESSFUL))
                                 .order_by(DataLoad.id.desc()).limit(1))


@contextmanager
def exclusive_load(engine: Engine) -> Iterator[None]:
    """Hold the load lock for the duration of the block. SQLite (tests, local files) has a single writer anyway."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as connection, connection.begin():
        if not connection.scalar(select(func.pg_try_advisory_xact_lock(LOCK_KEY))):
            raise LoadInProgress("another load is running; run this one when it has finished")
        yield  # the lock is released when this transaction ends


def resolve_interrupted(engine: Engine) -> int:
    """Record every `running` load as failed (interrupted). Call only while holding the load lock: then none of them
    can still be running. Returns how many were resolved."""
    with engine.begin() as connection:
        result = connection.execute(update(DataLoad).where(DataLoad.status == "running").values(
            status="failed", finished_at=_now(), error=INTERRUPTED))
        return result.rowcount or 0


def run_load(engine: Engine, loader: str, work: Callable[[Session], LoadOutcome], *, dry_run: bool = False) -> LoadResult:
    """Run `work` in one transaction and record it. `work` must not commit. A dry run rolls back and is not recorded."""
    if loader not in LOADERS:
        raise ValueError(f"unknown loader {loader!r}")
    if not dry_run and not inspect(engine).has_table(DataLoad.__tablename__):
        raise LoadHistoryMissing("table data_load is missing: run `alembic upgrade head` before loading")
    with exclusive_load(engine):
        if not dry_run:
            resolve_interrupted(engine)
        return _run_locked(engine, loader, work, dry_run)


def _run_locked(engine: Engine, loader: str, work: Callable[[Session], LoadOutcome], dry_run: bool) -> LoadResult:
    load_id: int | None = None
    previous: str | None = None
    if not dry_run:
        previous = last_recorded_fingerprint(engine)
        with engine.begin() as connection:
            key = connection.execute(insert(DataLoad).values(
                loader=loader, status="running", started_at=_now(), sources_total=0, sources_loaded=0, changed=False,
            )).inserted_primary_key
            if key is None:
                raise RuntimeError("the database returned no id for the new data_load row")
            load_id = key[0]

    try:
        with Session(engine) as session:
            before = dataset_fingerprint(session)
            outcome = work(session)
            session.flush()
            after = dataset_fingerprint(session)
            changed = after != (previous if previous is not None else before)
            status = "succeeded" if outcome.sources_loaded == outcome.sources_total else "partial"
            if dry_run:
                session.rollback()
            else:
                session.execute(update(DataLoad).where(DataLoad.id == load_id).values(
                    status=status, finished_at=_now(), sources_total=outcome.sources_total,
                    sources_loaded=outcome.sources_loaded, changed=changed, dataset_fingerprint=after,
                    detail={"sources": outcome.detail, "drift": previous is not None and before != previous},
                ))
                session.commit()
    except BaseException as exc:
        if load_id is not None:
            with engine.begin() as connection:
                connection.execute(update(DataLoad).where(DataLoad.id == load_id).values(
                    status="failed", finished_at=_now(), error=_error_text(exc)))
        raise
    return LoadResult(load_id=load_id, status=status, changed=changed, fingerprint=after, outcome=outcome)


def main(argv: Sequence[str] | None = None) -> None:
    """`python -m asa_golf.loads`: the load history for operators (with error text), or resolve interrupted loads."""
    parser = argparse.ArgumentParser(description="Show the load history (data_load) of the database in DATABASE_URL.")
    parser.add_argument("--recent", type=int, default=10, help="how many loads to show, newest first (default 10)")
    parser.add_argument("--resolve-interrupted", action="store_true",
                        help="record loads left 'running' by a stopped loader as failed (takes the load lock)")
    args = parser.parse_args(argv)
    engine = create_engine(os.environ["DATABASE_URL"])
    if args.resolve_interrupted:
        with exclusive_load(engine):
            print(f"resolved {resolve_interrupted(engine)} interrupted load(s)")
    with Session(engine) as session:
        loads = session.scalars(select(DataLoad).order_by(DataLoad.id.desc()).limit(max(1, args.recent))).all()
        for load in loads:
            sources = f"{load.sources_loaded}/{load.sources_total}"
            print(f"{load.id:>5}  {load.loader:<15} {load.status:<9} changed={str(load.changed).lower():<5} "
                  f"sources={sources:<7} started={load.started_at:%Y-%m-%d %H:%M:%S}  {load.error or ''}".rstrip())
        if not loads:
            print("no loads recorded")
    engine.dispose()


if __name__ == "__main__":
    main()
