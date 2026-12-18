import copy
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.orm import Session

from asa_golf.clippd import load_tournament, parse_team_results, parse_tournament, read_board
from asa_golf.ingest import (
    backfill_round_details,
    check_team_scores,
    ingest_team_results,
    ingest_tournament,
    load_roster,
    match_roster,
    register_source,
)
from asa_golf.models import (
    Base,
    HoleScore,
    Player,
    RoundScore,
    SchoolTeam,
    TeamResult,
    TeamRoundResult,
    TournamentRound,
)
from asa_golf.schemas import PlayerRound

DATA = Path(__file__).resolve().parents[1] / "data"
BIG_WEST = DATA / "raw/clippd/234273_2025_big_west_women_player.html"
THOMPSON = DATA / "raw/clippd/232994_2025_thompson_invitational_player.html"
BIG_WEST_TEAM = DATA / "raw/clippd/234273_2025_big_west_women_team.html"
THOMPSON_TEAM = DATA / "raw/clippd/232994_2025_thompson_invitational_team.html"
ROSTER = load_roster(DATA / "roster/ucdavis_womens_golf_2024-25.json")


def test_big_west_excludes_substitute_and_keeps_uc_davis_only():
    data = load_tournament(BIG_WEST)
    assert data.gender == "Women"
    assert [p.player_name for p in data.players] == [
        "Vani Karimanal", "Yu Bai", "Skyler May", "Abigail Leighton", "Lauren Calderon",
    ]
    assert [e.player_name for e in data.excluded] == ["Elina Kuang"]
    assert data.courses[0].total_yards == 6315


def test_thompson_loads_all_uc_davis_rounds_with_course_totals():
    data = load_tournament(THOMPSON)
    assert len(data.players) == 5
    assert not data.excluded
    assert data.courses[0].total_par == 72
    assert data.courses[0].total_yards == 5993


def test_player_round_rejects_hole_sum_mismatch():
    with pytest.raises(ValidationError):
        PlayerRound(round_number=1, strokes=[4] * 17 + [5], total_strokes=74)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_ingest_is_idempotent_and_stores_hole_level_scores(session):
    data = load_tournament(BIG_WEST)
    ingest_tournament(session, data, ROSTER)
    session.commit()
    ingest_tournament(session, data, ROSTER)
    session.commit()

    assert session.scalar(select(func.count(RoundScore.id))) == 15
    assert session.scalar(select(func.count(HoleScore.hole_number))) == 15 * 18


def test_ingest_rejects_men_and_out_of_season_events(session):
    data = load_tournament(BIG_WEST)
    with pytest.raises(ValueError, match="only women"):
        ingest_tournament(session, data.model_copy(update={"gender": "Men"}), ROSTER)
    with pytest.raises(ValueError, match="season"):
        ingest_tournament(session, data.model_copy(update={"start_date": date(2023, 4, 13)}), ROSTER)


def _cancel_round(board: dict, round_number: int, player_to_par: int) -> dict:
    """The board as if the round had been cancelled before it was played.

    In event 239598 (round 3 cancelled) every player and team shows 0 strokes and 0 to-par for that round.
    Clippd marks other unplayed rounds, such as a substitute's, with a to-par of 100000.
    """
    board = copy.deepcopy(board)
    for status in board["tournament"]["roundStatuses"]:
        if int(status["roundId"]) == round_number:
            status["status"] = "CANCELLED"
    i = round_number - 1
    for p in board["playerLeaderboard"]["results"]:
        p["totalStrokes"] -= p["strokes"][i]
        p["totalScore"] += player_to_par - p["scores"][i]
        p["strokes"][i], p["scores"][i] = 0, player_to_par
        p["rounds"][i]["strokes"] = []
    for t in board["teamLeaderboard"]["results"]:
        t["totalStrokes"] -= t["strokes"][i]
        t["totalScore"] -= t["scores"][i]
        t["strokes"][i] = t["scores"][i] = 0
    return board


def test_team_leaderboard_has_every_school_with_round_scores_and_ties():
    big_west = parse_team_results(read_board(BIG_WEST_TEAM))
    assert len(big_west.teams) == 9
    ucd = next(t for t in big_west.teams if t.school_name == "UC Davis")
    assert (ucd.position, ucd.is_tied) == (2, False)
    assert [(r.strokes, r.to_par) for r in ucd.rounds] == [(294, 6), (298, 10), (289, 1)]
    assert (ucd.total_strokes, ucd.total_to_par) == (881, 17)

    thompson = parse_team_results(read_board(THOMPSON_TEAM))
    eleventh = [t for t in thompson.teams if t.position == 11]
    assert sorted(t.school_name for t in eleventh) == ["Fresno State", "UC Davis"]
    assert all(t.is_tied for t in eleventh)


def test_team_ingest_is_idempotent_and_stores_no_competitor_players(session):
    board = read_board(BIG_WEST_TEAM)
    data, teams = parse_tournament(board), parse_team_results(board)
    for _ in range(2):
        source = register_source(session, BIG_WEST_TEAM, board)
        ingest_tournament(session, data, ROSTER, source)
        ingest_team_results(session, data, teams, source)
        session.commit()

    assert session.scalar(select(func.count(TeamResult.id))) == 9
    assert session.scalar(select(func.count()).select_from(TeamRoundResult)) == 27
    ids_before = sorted(session.scalars(select(TeamResult.id)))
    ingest_team_results(session, data, teams, source)
    session.commit()
    assert sorted(session.scalars(select(TeamResult.id))) == ids_before  # natural-key update keeps ids
    assert session.scalar(select(func.count(SchoolTeam.id))) == 9
    competitors = {p["playerName"] for p in board["playerLeaderboard"]["results"] if p["schoolName"] != "UC Davis"}
    stored_players = set(session.scalars(select(Player.full_name)))
    assert stored_players <= {p.full_name for p in ROSTER.players}
    assert competitors and not competitors & stored_players

    with pytest.raises(ValueError, match="not complete"):
        ingest_team_results(session, data.model_copy(update={"is_complete": False}), teams, source)


@pytest.mark.parametrize("player_to_par", [0, 100000], ids=["observed-zero", "sentinel"])
def test_cancelled_round_is_kept_as_status_without_scores(session, player_to_par):
    board = _cancel_round(read_board(BIG_WEST_TEAM), 3, player_to_par)
    data, teams = parse_tournament(board), parse_team_results(board)
    assert [c.status for c in data.courses] == ["ACTIVE", "ACTIVE", "CANCELLED"]
    assert len(data.players) == 5

    source = register_source(session, BIG_WEST_TEAM, board)
    ingest_tournament(session, data, ROSTER, source)
    ingest_team_results(session, data, teams, source)
    session.commit()

    assert session.scalar(select(TournamentRound.status).where(TournamentRound.round_number == 3)) == "CANCELLED"
    assert session.scalar(select(func.max(RoundScore.round_number))) == 2
    assert session.scalar(select(func.max(TeamRoundResult.round_number))) == 2
    ucd = session.scalar(select(TeamResult).where(TeamResult.school_name_reported == "UC Davis"))
    assert (ucd.rounds_counted, ucd.total_strokes, ucd.total_to_par) == (2, 294 + 298, 6 + 10)


def test_uc_davis_team_score_must_match_its_best_lineup_scores():
    board = read_board(BIG_WEST_TEAM)
    data, teams = parse_tournament(board), parse_team_results(board)
    check_team_scores(data, teams)

    next(t for t in teams.teams if t.school_name == "UC Davis").rounds[0].strokes += 1
    with pytest.raises(ValueError, match="best 4"):
        check_team_scores(data, teams)


def test_individual_entries_are_stored_but_do_not_count_for_the_team(session):
    board = copy.deepcopy(read_board(BIG_WEST_TEAM))
    calderon = next(p for p in board["playerLeaderboard"]["results"] if p["playerName"] == "Lauren Calderon")
    calderon["playerType"], calderon["teamLabel"] = "individual", "IND"
    data = parse_tournament(board)
    ingest_tournament(session, data, ROSTER)
    session.commit()

    entry_types = session.scalars(
        select(RoundScore.entry_type).join(Player).where(Player.full_name == "Lauren Calderon")
    )
    assert set(entry_types) == {"individual"}
    # Calderon's 74 counted for the team in round 2, so the lineup without her no longer adds up.
    with pytest.raises(ValueError, match="round 2"):
        check_team_scores(data, parse_team_results(board))


def test_legacy_course_id_gets_a_per_tournament_key_and_the_tournament_course_name():
    board = copy.deepcopy(read_board(BIG_WEST_TEAM))
    board["tournament"]["course"] = "University Ridge Course"
    for course in board["playerLeaderboard"]["courses"]:
        course["courseId"], course["courseName"] = "legacy", ""
    data = parse_tournament(board)
    assert {(c.course_id, c.course_name) for c in data.courses} == {("legacy:234273", "University Ridge Course")}


def test_backfill_fills_round_details_without_replacing_rows(session):
    ingest_tournament(session, load_tournament(THOMPSON), ROSTER)
    session.commit()
    # Rows as they were stored before starting holes and team labels existed.
    session.execute(update(RoundScore).values(team_label=None, starting_hole=None))
    session.commit()
    ids_before = sorted(session.scalars(select(RoundScore.id)))

    board = read_board(THOMPSON_TEAM)
    data = parse_tournament(board)
    source = register_source(session, THOMPSON_TEAM, board)
    assert backfill_round_details(session, data, ROSTER, source) == {"rounds_updated": 15}
    ingest_team_results(session, data, parse_team_results(board), source)
    session.commit()

    assert sorted(session.scalars(select(RoundScore.id))) == ids_before
    assert set(session.scalars(select(RoundScore.starting_hole))) == {8, 9, 10}
    assert set(session.scalars(select(RoundScore.team_label))) == {"A"}
    assert session.scalar(select(func.count(TeamResult.id))) == 17


def test_elvira_and_elle_rastvortseva_resolve_to_one_canonical_player(session):
    assert match_roster("Elvira Rastvortseva", ROSTER).full_name == "Elle Rastvortseva"
    assert match_roster("Elle Rastvortseva", ROSTER).full_name == "Elle Rastvortseva"

    # SYNTHETIC: two copies of a real board, each with one UC Davis player renamed to one Clippd spelling.
    base = read_board(BIG_WEST_TEAM)
    for tournament_id, clippd_name in (("SYNTHETIC-1", "Elvira Rastvortseva"), ("SYNTHETIC-2", "Elle Rastvortseva")):
        board = copy.deepcopy(base)
        board["tournament"]["tournamentId"] = tournament_id
        player = next(p for p in board["playerLeaderboard"]["results"] if p["playerName"] == "Lauren Calderon")
        player["playerName"], player["playerId"] = clippd_name, "21158"
        ingest_tournament(session, parse_tournament(board), ROSTER)
    session.commit()

    players = session.scalars(select(Player).where(Player.full_name.like("%Rastvortseva%"))).all()
    assert [(p.full_name, p.clippd_player_id) for p in players] == [("Elle Rastvortseva", "21158")]
    assert session.scalar(select(func.count(RoundScore.id)).where(RoundScore.player_id == players[0].id)) == 6
