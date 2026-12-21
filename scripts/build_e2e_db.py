"""Build a SQLite database from the repository's own sources, for the dashboard's end-to-end tests.

    uv run python scripts/build_e2e_db.py .e2e/asa.db

It loads the two saved Clippd tournament pages and the 17 official-PDF records with the committed review
decisions, through the recorded loaders, so the result holds the same data as Neon plus a load history. It needs no
credentials and writes nothing but the given file.
"""

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from asa_golf.clippd import has_team_results, parse_team_results, parse_tournament, read_board
from asa_golf.historical.load import load_all
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.loads import LoadOutcome, run_load
from asa_golf.models import Base, HistEvent, Tournament

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["data/raw/clippd/234273_2025_big_west_women_team.html", "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
ROSTER = "data/roster/ucdavis_womens_golf_2024-25.json"


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    os.chdir(ROOT)  # source documents are recorded with repository-relative paths
    engine = create_engine(f"sqlite:///{out}")
    event.listen(engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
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
    print(f"wrote {out}: {tournaments} hole-level tournaments, {events} historical events, "
          f"loads {[(result.status, result.changed) for result in loads]}")


if __name__ == "__main__":
    main()
