import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from asa_golf.api import create_app
from asa_golf.clippd import parse_team_results, parse_tournament, read_board
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.models import Base

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "data/raw/clippd/234273_2025_big_west_women_team.html",
         ROOT / "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
LOCAL = {"base_url": "http://127.0.0.1:8000", "client": ("127.0.0.1", 50000)}


@pytest.fixture(scope="module")
def client():
    """The API over an in-memory database holding the two real 2025 events, parsed from the saved pages."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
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
    with TestClient(create_app(engine), **LOCAL) as test_client:
        yield test_client


def get(client, path, status=200, **params):
    response = client.get(f"/api/v1{path}", params=params)
    assert response.status_code == status, response.text
    return response.json()


def test_health_and_catalog(client):
    assert get(client, "/health") == {"status": "ok", "database": "ok", "api_version": "1.0.0"}
    seasons = get(client, "/seasons")
    assert seasons["data"] == [{"label": "2024-25", "start_year": 2024, "tournaments": 2, "player_rounds": 30,
                                "team_results": 26, "roster_players": 5}]
    assert seasons["meta"]["data_version"] is not None
    tournaments = get(client, "/tournaments", season="2024-25")["data"]
    assert [(t["tournament_id"], t["uc_davis_finish"]) for t in tournaments] == [("232994", "T11"), ("234273", "2")]
    assert [r["course_id"] for r in tournaments[1]["rounds"]] == ["EB-USA-207"] * 3
    assert get(client, "/tournaments", season="2019-20")["data"] == []


def test_players(client):
    listed = get(client, "/players")["data"]
    assert sorted(p["name"] for p in listed["players"]) == [
        "Abby Leighton", "Lauren Calderon", "Skyler May", "Vani Karimanal", "Yu Bai"]
    assert listed["comparison"]["n_rounds"] == 30
    vani = next(p for p in listed["players"] if p["name"] == "Vani Karimanal")
    summary = get(client, f"/players/{vani['player_id']}/summary")["data"]
    assert summary["n_rounds"] == 6 and summary["scoring_average"]["mean"] == pytest.approx(431 / 6)
    assert summary["average_strokes_vs_field"]["n"] == 6 and summary["warnings"]
    trend = get(client, f"/players/{vani['player_id']}/trends", season="2024-25")["data"]
    assert [t["tournament_id"] for t in trend["tournaments"]] == ["232994", "234273"]
    assert trend["field_basis"] == "team_score_proxy"
    assert any("not a true field scoring average" in w for w in summary["warnings"])
    scoring = get(client, f"/players/{vani['player_id']}/scoring", tournament_id="234273")["data"]
    assert scoring["n_rounds"] == 3 and scoring["cluster_level"] == "round"
    empty = get(client, f"/players/{vani['player_id']}/trends", season="2022-23")["data"]
    assert empty["n_rounds"] == 0 and empty["scoring_average"]["status"] == "no_data"


def test_team_endpoints(client):
    results = get(client, "/team/results")["data"]
    assert [t["finish_label"] for t in results["tournaments"]] == ["T11", "2"]
    assert results["average_finish_percentile"]["status"] == "insufficient"  # only 2 tournaments
    scoring = get(client, "/team/scoring", season="2024-25")["data"]
    assert [p["n_holes"] for p in scoring["by_par"]] == [120, 300, 120]
    individual = get(client, "/team/scoring", entry_type="individual")["data"]
    assert individual["n_holes"] == 0 and individual["overall"]["average_to_par"]["status"] == "no_data"
    segments = get(client, "/team/segments")["data"]
    assert segments["n_rounds_used"] == 30 and segments["holes_played_first_and_last"] == 2


def test_tournament_and_course_endpoints(client):
    team = get(client, "/tournaments/234273/team-results")["data"]
    assert (team["position"], team["field_size"], team["total_strokes"]) == (2, 9, 881)
    assert all(not any(k.startswith("player") for k in entry) for entry in team["field"])
    segments = get(client, "/tournaments/234273/segments")["data"]
    assert segments["starting_holes"] == {"1": 15} and segments["finish_minus_start_within_hole"]["status"] == "insufficient"
    holes = get(client, "/tournaments/232994/holes")["data"]
    assert len(holes["holes"]) == 18 and len(holes["rankings"][0]["best"]) == 3
    assert get(client, "/tournaments/232994/holes", min_scores=100)["data"]["rankings"][0]["best"] == []
    course = get(client, "/courses/EB-USA-207/holes", season="2024-25")["data"]
    assert {h["course_id"] for h in course["holes"]} == {"EB-USA-207"} and len(course["holes"]) == 18


def test_errors_use_one_format(client):
    assert get(client, "/players/999/summary", 404)["error"]["code"] == "player_not_found"
    assert get(client, "/tournaments/999999/holes", 404)["error"]["code"] == "tournament_not_found"
    assert get(client, "/courses/NOPE-1/holes", 404)["error"]["code"] == "course_not_found"
    assert get(client, "/tournaments", 422, season="2025")["error"]["code"] == "invalid_season"
    invalid = get(client, "/players/0/summary", 422)["error"]
    assert invalid["code"] == "invalid_request" and invalid["details"]
    assert get(client, "/team/scoring", 422, entry_type="coach")["error"]["code"] == "invalid_request"
    assert get(client, "/nothing-here", 404)["error"]["code"] == "not_found"


def test_the_api_is_read_only_and_documented(client):
    spec = client.get("/api/v1/openapi.json").json()
    methods = {method for operations in spec["paths"].values() for method in operations}
    assert methods == {"get"}
    assert {"/api/v1/team/results", "/api/v1/players/{player_id}/trends", "/api/v1/tournaments/{tournament_id}/holes"} <= set(spec["paths"])
    assert client.get("/api/v1/docs").status_code == 200
    assert client.post("/api/v1/team/results").status_code == 405


def test_no_competitor_player_appears_in_any_response(client):
    competitors = {p["playerName"] for page in PAGES for p in read_board(page)["playerLeaderboard"]["results"]
                   if p.get("schoolName") != "UC Davis"}
    assert len(competitors) > 100
    vani = next(p for p in get(client, "/players")["data"]["players"] if p["name"] == "Vani Karimanal")
    paths = ["/seasons", "/tournaments", "/players", "/team/results", "/team/scoring", "/team/segments",
             "/tournaments/234273/team-results", "/tournaments/232994/team-results", "/tournaments/234273/holes",
             f"/players/{vani['player_id']}/trends", f"/players/{vani['player_id']}/summary"]
    text = json.dumps([get(client, path) for path in paths])
    assert not [name for name in competitors if name in text]


def test_missing_database_configuration_is_reported_without_details(monkeypatch):
    monkeypatch.delenv("ASA_GOLF_API_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(create_app(), **LOCAL) as unconfigured:
        assert unconfigured.get("/api/v1/health").status_code == 503
        response = unconfigured.get("/api/v1/seasons")
        assert response.status_code == 503 and response.json()["error"]["code"] == "database_not_configured"


def test_only_requests_made_on_this_machine_are_answered(client):
    other_machine = {"base_url": "http://127.0.0.1:8000", "client": ("192.0.2.10", 50000)}
    rebound_page = {"base_url": "http://attacker.example:8000", "client": ("127.0.0.1", 50000)}
    for setup in (other_machine, rebound_page):
        with TestClient(client.app, **setup) as outside:
            response = outside.get("/api/v1/seasons")
            assert response.status_code == 403 and response.json()["error"]["code"] == "local_only"
    with TestClient(client.app, base_url="http://localhost:8000", client=("::1", 50000)) as ipv6_local:
        assert ipv6_local.get("/api/v1/seasons").status_code == 200


def test_scorecards_show_holes_in_play_order(client):
    cards = get(client, "/tournaments/232994/scorecards", round_number=3)["data"]
    assert len(cards) == 5 and {c["round_number"] for c in cards} == {3}
    vani = next(c for c in cards if c["player_name"] == "Vani Karimanal")
    assert (vani["strokes"], vani["to_par"], vani["starting_hole"], vani["complete"]) == (73, 1, 8, True)
    first_seven = sorted((h for h in vani["holes"] if h["play_position"] <= 7), key=lambda h: h["play_position"])
    assert [h["hole_number"] for h in first_seven] == [8, 9, 10, 11, 12, 13, 14]
    assert sum(h["score_type"] == "bogey" for h in first_seven) == 4  # as the official recap describes
    assert get(client, "/tournaments/232994/scorecards", 404, player_id=999)["error"]["code"] == "player_not_found"
