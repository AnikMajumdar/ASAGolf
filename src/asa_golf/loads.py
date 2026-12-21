"""Load history and the dataset's content fingerprint.

Every loader run except a dry run is recorded in `data_load`:
- The `running` row is written first, through its own connection.
- The final status commits in the same transaction as the data, so a recorded success always matches the data.
- A failure is recorded through a separate connection after the data changes have rolled back.

A load has `changed` the data when the fingerprint after it differs from the last recorded version, or, before
any history exists, from the content found before the load. The fingerprint covers every data table by content
only. It leaves out `source_document.ingested_at` and the ids of round scores, which a full ingest recreates, so
an identical reload is never a change. A data change made outside a loader (for example a manual delete) shows up
as `drift` at the next load, and that load records the change.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Table, insert, inspect, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .models import Base, DataLoad, RoundScore

LOADERS = ("clippd", "clippd_backfill", "historical")
SUCCESSFUL = ("succeeded", "partial")
NOT_FINGERPRINTED = frozenset({DataLoad.__tablename__})
LEFT_OUT = {"source_document": {"ingested_at"}, "round_score": {"id"}}


class LoadHistoryMissing(RuntimeError):
    """The data_load table does not exist yet."""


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


def run_load(engine: Engine, loader: str, work: Callable[[Session], LoadOutcome], *, dry_run: bool = False) -> LoadResult:
    """Run `work` in one transaction and record it. `work` must not commit. A dry run rolls back and is not recorded."""
    if loader not in LOADERS:
        raise ValueError(f"unknown loader {loader!r}")
    load_id: int | None = None
    previous: str | None = None
    if not dry_run:
        if not inspect(engine).has_table(DataLoad.__tablename__):
            raise LoadHistoryMissing("table data_load is missing: run `alembic upgrade head` before loading")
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
