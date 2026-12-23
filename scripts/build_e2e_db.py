"""Build the end-to-end test database from the repository's own sources.

    uv run python scripts/build_e2e_db.py .e2e/asa.db                                  # a SQLite file
    uv run python scripts/build_e2e_db.py postgresql+psycopg://USER:PASSWORD@localhost/asa_golf_e2e

It loads the two saved Clippd tournament pages and the 17 official-PDF records with the committed review
decisions, through the recorded loaders: the same tournaments, rounds, team results and historical records as Neon
(Neon also lists the two Clippd player-view pages among its source documents), plus a load history. A SQLite file
is recreated from the models; a PostgreSQL database (which must be a disposable one) gets the real migrations first.
It needs no credentials beyond the target and writes nothing else. Running it again changes nothing.
"""

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from asa_golf.clippd import has_team_results, parse_team_results, parse_tournament, read_board
from asa_golf.historical.load import load_all
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.loads import LoadOutcome, run_load
from asa_golf.models import Base, HistEvent, Tournament

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["data/raw/clippd/234273_2025_big_west_women_team.html", "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
ROSTER = "data/roster/ucdavis_womens_golf_2024-25.json"


def sqlite_database(path: str) -> Engine:
    out = Path(path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    engine = create_engine(f"sqlite:///{out}")
    event.listen(engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    return engine


def postgres_database(url: str) -> Engine:
    if "test" not in (make_url(url).database or "") and "e2e" not in (make_url(url).database or ""):
        raise SystemExit("refusing: the PostgreSQL database name must contain 'test' or 'e2e' (a disposable database)")
    os.environ["DATABASE_URL"] = url  # read by alembic/env.py
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")
    return create_engine(url)


def main() -> None:
    target = sys.argv[1]
    os.chdir(ROOT)  # source documents are recorded with repository-relative paths
    engine = postgres_database(target) if "://" in target else sqlite_database(target)
    roster = load_roster(Path(ROSTER))

    def clippd(session: Session) -> LoadOutcome:
        for page in PAGES:
            board = read_board(Path(page))
            data = parse_tournament(board)
            source = register_source(session, Path(page), board)
            ingest_tournament(session, data, roster, source)
            if has_team_results(board):
                ingest_team_results(session, data, parse_team_results(board), source)
        return LoadOutcome(len(PAGES), len(PAGES))

    def historical(session: Session) -> LoadOutcome:
        outcomes = load_all(session, ROOT)
        return LoadOutcome(len(outcomes), sum(outcome.startswith("loaded") for _, outcome, _ in outcomes))

    loads = [run_load(engine, "clippd", clippd), run_load(engine, "historical", historical)]
    with Session(engine) as session:
        tournaments = session.scalar(select(func.count(Tournament.id)))
        events = session.scalar(select(func.count(HistEvent.id)))
    where = engine.url.render_as_string(hide_password=True)
    print(f"built {where}: {tournaments} hole-level tournaments, {events} historical events, "
          f"loads {[(result.status, result.changed) for result in loads]}")


if __name__ == "__main__":
    main()
