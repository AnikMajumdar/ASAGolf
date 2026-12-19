import ast
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.orm import Session

from asa_golf.analytics.records import TeamResultRecord
from asa_golf.clippd import parse_team_results, parse_tournament, read_board
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.models import Base, HoleScore, Player, RosterMembership, RoundScore
from asa_golf.queries import list_seasons, load_player_rounds, load_team_results
from asa_golf.report import build_report, render_text

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "data/raw/clippd/234273_2025_big_west_women_team.html",
         ROOT / "data/raw/clippd/232994_2025_thompson_invitational_team.html"]


@pytest.fixture
def loaded():
    """An in-memory database holding the two real 2025 events, parsed from the saved pages."""
    engine = create_engine("sqlite://")
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    roster = load_roster(ROOT / "data/roster/ucdavis_womens_golf_2024-25.json")
    with Session(engine) as session:
        for page in PAGES:
            board = read_board(page)
            data, source = parse_tournament(board), register_source(session, page, board)
            ingest_tournament(session, data, roster, source)
            ingest_team_results(session, data, parse_team_results(board), source)
        session.commit()
        yield session


def test_player_rounds_are_complete_uc_davis_rounds_with_starting_holes(loaded):
    rounds = load_player_rounds(loaded)
    assert len(rounds) == 30 and all(r.is_complete for r in rounds)
    assert sorted({r.player_name for r in rounds}) == [
        "Abby Leighton", "Lauren Calderon", "Skyler May", "Vani Karimanal", "Yu Bai"]
    assert Counter(r.starting_hole for r in rounds) == {1: 15, 8: 3, 9: 6, 10: 6}
    assert load_player_rounds(loaded, seasons=["2023-24"]) == []
    assert {r.tournament_id for r in load_player_rounds(loaded, tournament_ids=["234273"])} == {"234273"}
    assert list_seasons(loaded) == ["2024-25"]


def test_only_players_on_that_seasons_roster_are_loaded(loaded):
    player_id = loaded.scalar(select(Player.id).where(Player.full_name == "Yu Bai"))
    loaded.execute(delete(RosterMembership).where(RosterMembership.player_id == player_id))
    assert "Yu Bai" not in {r.player_name for r in load_player_rounds(loaded)}


def test_rounds_without_hole_scores_never_reach_hole_level_analytics(loaded):
    # A round total with no hole scores is what a round-total-only record would look like.
    score_id = loaded.scalar(select(RoundScore.id).limit(1))
    loaded.execute(delete(HoleScore).where(HoleScore.round_score_id == score_id))
    assert len(load_player_rounds(loaded)) == 29


def test_team_results_are_team_level(loaded):
    teams = load_team_results(loaded)
    assert len(teams) == 26 and {len(t.rounds) for t in teams} == {3}
    ucd = sorted((t.tournament_id, t.position, t.is_tied, t.total_strokes) for t in teams if t.school_id == "3540")
    assert ucd == [("232994", 11, True, 880), ("234273", 2, False, 881)]
    assert not {"player_id", "player_name"} & set(TeamResultRecord.model_fields)


def test_report_on_the_2025_events(loaded):
    report = build_report(loaded, player_names=["Vani Karimanal"])
    assert (report.scope.n_rounds, report.scope.n_holes, report.scope.n_team_results) == (30, 540, 26)
    assert [t.finish_label for t in report.team.tournaments] == ["T11", "2"]
    big_west = report.team.tournaments[1]
    assert big_west.field_average_total == pytest.approx((867 + 883 + 893 + 897 + 905 + 906 + 910 + 936) / 8)
    assert report.team_scoring.for_par(3).n_holes == 120 and report.team_scoring.for_par(4).n_holes == 300
    assert report.segments.n_rounds_used == 30 and report.segments.excluded_rounds == {}
    assert report.player_trends[0].scoring_average.mean == pytest.approx(431 / 6)
    text = render_text(report)
    assert "2025 Big West Women's Golf Championship" in text and "T11" in text
    with pytest.raises(ValueError, match="Nobody"):
        build_report(loaded, player_names=["Nobody"])


def test_the_analytics_package_never_imports_database_code():
    for path in (ROOT / "src/asa_golf/analytics").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        absolute = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        absolute |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level == 0}
        assert not {m for m in absolute if m.split(".")[0] in {"sqlalchemy", "psycopg"} or m.startswith("asa_golf")}, path.name
        assert not any(isinstance(node, ast.ImportFrom) and node.level > 1 for node in ast.walk(tree)), path.name
