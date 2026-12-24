import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from asa_golf.api import create_app
from asa_golf.api.routes import API_VERSION
from asa_golf.clippd import parse_team_results, parse_tournament, read_board
from asa_golf.historical.load import load_all
from asa_golf.historical.pdf_records import PDF_DIR, competitor_name_keys, parse_pdf
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.models import Base

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "data/raw/clippd/234273_2025_big_west_women_team.html",
         ROOT / "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
LOCAL = {"base_url": "http://127.0.0.1:8000", "client": ("127.0.0.1", 50000)}


HELD = ("Linette Jun", "Alexandra Tomita")


def memory_engine() -> Engine:
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    return engine


def load_2025(engine: Engine) -> None:
    roster = load_roster(ROOT / "data/roster/ucdavis_womens_golf_2024-25.json")
    with Session(engine) as session:
        for page in PAGES:
            board = read_board(page)
            data, source = parse_tournament(board), register_source(session, page, board)
            ingest_tournament(session, data, roster, source)
            ingest_team_results(session, data, parse_team_results(board), source)
        session.commit()


@pytest.fixture(scope="module")
def client():
    """The API over an in-memory database holding the two real 2025 events, parsed from the saved pages."""
    engine = memory_engine()
    load_2025(engine)
    with TestClient(create_app(engine), **LOCAL) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def full_client():
    """The 2025 events plus the 17 historical round-total events, loaded with the committed review decisions."""
    engine = memory_engine()
    load_2025(engine)
    with Session(engine) as session:
        load_all(session, ROOT)
        session.commit()
    with TestClient(create_app(engine), **LOCAL) as test_client:
        yield test_client


def get(client, path, status=200, **params):
    response = client.get(f"/api/v1{path}", params=params)
    assert response.status_code == status, response.text
    return response.json()


def test_health_and_catalog(client):
    assert get(client, "/health") == {"status": "ok", "database": "ok", "api_version": API_VERSION}
    seasons = get(client, "/seasons")
    assert seasons["data"] == [{"label": "2024-25", "start_year": 2024, "tournaments": 2, "player_rounds": 30,
                                "team_results": 26, "roster_players": 5, "historical_events": 0,
                                "historical_team_results": 0, "historical_player_rounds": 0,
                                "data_granularity": "hole_level"}]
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
             f"/players/{vani['player_id']}/trends", f"/players/{vani['player_id']}/summary", "/team/timeline",
             "/dataset"]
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


# --- Historical round totals ---------------------------------------------------------------------------------

def player_id(client, name: str) -> int:
    return next(p["player_id"] for p in get(client, "/players")["data"]["players"] if p["name"] == name)


def test_historical_seasons_are_no_longer_shown_as_empty(full_client):
    seasons = {s["label"]: s for s in get(full_client, "/seasons")["data"]}
    assert [(s["historical_events"], s["data_granularity"]) for s in seasons.values()] == [
        (10, "round_totals"), (7, "round_totals"), (0, "hole_level")]
    assert seasons["2021-22"]["tournaments"] == 0 and seasons["2021-22"]["historical_player_rounds"] > 0
    danner = player_id(full_client, "Naomi Danner")
    listed = next(p for p in get(full_client, "/players", season="2021-22")["data"]["players"] if p["player_id"] == danner)
    assert listed["rounds"] == 0 and listed["historical_events"] == 10
    summary = get(full_client, f"/players/{danner}/summary")["data"]
    assert (summary["n_rounds"], summary["historical_events"], summary["historical_rounds"]) == (0, 17, 49)


def test_historical_events_keep_source_values_and_expose_discrepancies(full_client):
    events = get(full_client, "/historical/events")["data"]
    assert len(events) == 17 and {e["data_granularity"] for e in events} == {"round_totals"}
    assert sum(e["review_status"] == "reviewed" for e in events) == 8
    assert [e["event_id"] for e in get(full_client, "/historical/events", season="2022-23")["data"]][0] == \
        "2022-09-12-hobble-creek-fall-classic"

    gunrock = get(full_client, "/historical/events/2022-02-28-gunrock-invitational")["data"]
    flagged = [t for t in gunrock["teams"] if t["review_status"] != "validated"]
    assert [(t["school_name"], t["total_strokes"], [r["strokes"] for r in t["rounds"]], t["rounds_sum"],
             t["total_minus_rounds"]) for t in flagged] == [("Sacramento State", 866, [285, 292, 288], 865, 1)]
    assert "865" in flagged[0]["review_note"]
    assert {t["total_minus_rounds"] for t in gunrock["teams"] if t is not flagged[0]} == {0}

    causeway = get(full_client, "/historical/events/2023-02-27-the-causeway-invitational")["data"]
    california = [t for t in causeway["teams"] if t["school_name"] == "California"]
    assert [(t["listing_order"], t["clippd_school_id"]) for t in california] == [(3, None), (6, None)]
    assert causeway["rounds"] == 1 and causeway["uc_davis_finish"] == "7" and causeway["uc_davis_round_strokes"] == [303]
    ucd = next(t for t in causeway["teams"] if t["is_uc_davis"])
    assert ucd["clippd_school_id"] == "3540"

    show = get(full_client, "/historical/events/2022-02-14-the-show")["data"]
    team = next(t for t in show["teams"] if t["is_uc_davis"])
    by_round = [sum(p["rounds"][i]["strokes"] for p in show["players"]) for i in range(3)]
    assert len(show["players"]) == 4 and by_round == [r["strokes"] for r in team["rounds"]] == [305, 301, 322]


def test_held_identities_appear_only_as_unresolved_event_entries(full_client):
    badger = get(full_client, "/historical/events/2021-09-19-badger-invitational")["data"]
    assert [(e["name_as_printed"], e["identity_status"]) for e in badger["unresolved_entries"]] == [
        ("Linette Jun *", "held"), ("Alexandra Tomita", "held")]
    assert all("player_id" not in e for e in badger["unresolved_entries"])
    assert not any(name in json.dumps(badger["players"]) for name in HELD)

    ids = [p["player_id"] for p in get(full_client, "/players")["data"]["players"]]
    responses = [get(full_client, "/players"), get(full_client, "/seasons"), get(full_client, "/historical/events"),
                 get(full_client, "/team/timeline"), get(full_client, "/historical/players")]
    responses += [get(full_client, f"/historical/players/{i}") for i in ids]
    responses += [get(full_client, f"/players/{i}/summary") for i in ids]
    for event_id in [e["event_id"] for e in get(full_client, "/historical/events")["data"]]:
        detail = get(full_client, f"/historical/events/{event_id}")["data"]
        responses.append({k: v for k, v in detail.items() if k != "unresolved_entries"})
    text = json.dumps(responses)
    assert not [name for name in HELD if name in text]


def test_historical_player_summary_treats_each_event_as_one_unit(full_client):
    danner = get(full_client, f"/historical/players/{player_id(full_client, 'Naomi Danner')}")["data"]
    summary = danner["summary"]
    assert (len(danner["events"]), summary["n_events"], summary["n_rounds"]) == (17, 17, 49)
    assert summary["scoring_average"]["n_clusters"] == 17 and summary["scoring_average"]["status"] == "ok"
    assert summary["average_to_par"]["n"] == summary["n_rounds_with_par"] == 49
    assert summary["warnings"][0].startswith("round totals only")
    mata = get(full_client, f"/historical/players/{player_id(full_client, 'Marina Mata')}", season="2022-23")["data"]
    assert {e["name_as_printed"] for e in mata["events"] if e["identity_basis"] == "alias"} == {"Marina Mata De La Barata *"}
    wang = get(full_client, f"/historical/players/{player_id(full_client, 'Keira Wang')}")["data"]["summary"]
    assert (wang["n_events"], wang["scoring_average"]["status"], wang["scoring_average"]["ci"]) == (1, "insufficient", None)
    vani = get(full_client, f"/historical/players/{player_id(full_client, 'Vani Karimanal')}")["data"]
    assert vani["events"] == [] and vani["summary"]["scoring_average"]["status"] == "no_data"


def test_no_competitor_player_appears_in_historical_responses(full_client):
    keys = set().union(*(competitor_name_keys(parse_pdf(pdf)) for pdf in sorted((ROOT / PDF_DIR).glob("*/*.pdf"))))
    assert len(keys) > 600
    events = [e["event_id"] for e in get(full_client, "/historical/events")["data"]]
    ids = [p["player_id"] for p in get(full_client, "/players")["data"]["players"]]
    responses = ([get(full_client, f"/historical/events/{e}")["data"] for e in events]
                 + [get(full_client, f"/historical/players/{i}")["data"] for i in ids]
                 + [get(full_client, "/historical/players")["data"], get(full_client, "/team/timeline")["data"]])
    # Some competitors share a UC Davis player's name (e.g. a Skyler May at Santa Clara in 2021-22), so UC Davis
    # names are removed first, as the parser's own privacy audit does.
    ucd_names = {p["name"] for p in get(full_client, "/players")["data"]["players"]}
    ucd_names |= {e[k] for r in responses if isinstance(r, dict) for group in ("players", "unresolved_entries", "events")
                  for e in r.get(group, []) for k in ("player_name", "name_as_printed") if k in e}
    text = json.dumps(responses)
    for name in sorted(ucd_names, key=len, reverse=True):
        text = text.replace(name, " ")
    assert not [key for key in keys if key in text]


def test_team_timeline_puts_both_datasets_on_one_team_level_timeline(full_client):
    timeline = get(full_client, "/team/timeline")
    data, events = timeline["data"], timeline["data"]["events"]
    assert timeline["meta"]["pagination"]["total"] == len(events) == 19
    assert [e["start_date"] for e in events] == sorted(e["start_date"] for e in events)
    assert {kind: sum(e["dataset"] == kind for e in events) for kind in ("hole_level", "round_totals")} == {
        "hole_level": 2, "round_totals": 17}

    # The same figures as each dataset's own endpoints.
    big_west = next(e for e in events if e["event_id"] == "234273")
    detail = get(full_client, "/tournaments/234273/team-results")["data"]
    assert (big_west["finish_label"], big_west["total_strokes"], big_west["field_size"]) == (
        detail["finish_label"], detail["total_strokes"], detail["field_size"])
    assert [r["strokes_vs_field"] for r in big_west["rounds"]] == [r["strokes_vs_field"] for r in detail["rounds"]]
    assert big_west["detail_path"] == "/api/v1/tournaments/234273" and all(r["to_par"] is not None for r in big_west["rounds"])
    for item in get(full_client, "/historical/events")["data"]:
        event = next(e for e in events if e["event_id"] == item["event_id"])
        assert (event["finish_label"], event["total_strokes"], event["field_size"], event["review_status"]) == (
            item["uc_davis_finish"], item["uc_davis_total_strokes"], item["field_size"], item["review_status"])
        assert [r["strokes"] for r in event["rounds"]] == item["uc_davis_round_strokes"]
        assert all(r["to_par"] is None for r in event["rounds"])  # the PDFs print no par for team rounds

    gunrock = next(e for e in events if e["event_id"] == "2022-02-28-gunrock-invitational")
    assert [(n["code"], n["status"]) for n in gunrock["data_quality"]] == [
        ("printed_total_differs_from_rounds", "source_discrepancy")]
    assert "Sacramento State" in gunrock["data_quality"][0]["message"]
    assert [n["code"] for n in next(e for e in events if e["event_id"] == "232994")["data_quality"]] == ["yardage_discrepancy"]

    periods = {s["period"]: s for s in data["seasons"]}
    assert list(periods) == ["2021-22", "2022-23", "2024-25"]
    assert periods["2021-22"]["n_events"] == 10 and periods["2021-22"]["average_round_vs_field"]["status"] == "ok"
    two_events = periods["2024-25"]["average_finish_percentile"]
    assert (two_events["n_clusters"], two_events["status"], two_events["ci"]) == (2, "insufficient", None)
    assert periods["2021-22"]["average_round_to_par"]["status"] == "no_data"  # historical team rounds have no par
    assert data["overall"]["n_events"] == 19 and data["overall"]["datasets"] == ["hole_level", "round_totals"]
    assert any("not a player-versus-field" in note for note in data["methodology"])


def test_timeline_filters_and_pages_without_changing_its_summaries(full_client):
    newest = get(full_client, "/team/timeline", order="desc", limit=5)
    assert newest["meta"]["pagination"] == {"limit": 5, "offset": 0, "total": 19, "returned": 5}
    assert newest["data"]["events"][0]["event_id"] == "234273" and newest["data"]["overall"]["n_events"] == 19
    historical = get(full_client, "/team/timeline", dataset="round_totals", season="2022-23")["data"]
    assert len(historical["events"]) == 7 and historical["overall"]["datasets"] == ["round_totals"]
    assert get(full_client, "/team/timeline", season="2023-24")["data"]["events"] == []


def test_lists_are_paginated_and_ordered(full_client):
    everything = get(full_client, "/historical/events")["data"]
    page = get(full_client, "/historical/events", limit=5, offset=15)
    assert [e["event_id"] for e in page["data"]] == [e["event_id"] for e in everything[15:]]
    assert page["meta"]["pagination"] == {"limit": 5, "offset": 15, "total": 17, "returned": 2}
    newest_first = get(full_client, "/historical/events", order="desc")["data"]
    assert [e["event_id"] for e in newest_first] == [e["event_id"] for e in reversed(everything)]
    assert get(full_client, "/tournaments", order="desc")["data"][0]["tournament_id"] == "234273"
    assert get(full_client, "/historical/events", offset=40)["data"] == []


def test_tournaments_report_documented_data_quality_notes(client):
    tournaments = {t["tournament_id"]: t for t in get(client, "/tournaments")["data"]}
    note = tournaments["232994"]["data_quality"][0]
    assert (note["code"], note["stored_value"], note["reported_value"], note["status"]) == (
        "yardage_discrepancy", "5993", "6013", "flagged")
    assert {r["yards"] for r in tournaments["232994"]["rounds"]} == {5993}  # the stored value is unchanged
    assert tournaments["234273"]["data_quality"] == []


def test_historical_players_list_matches_each_players_detail(full_client):
    listed = get(full_client, "/historical/players")
    by_name = {p["name"]: p for p in listed["data"]}
    assert "Vani Karimanal" not in by_name and "Yu Bai" not in by_name  # no round-total results
    danner = by_name["Naomi Danner"]
    detail = get(full_client, f"/historical/players/{danner['player_id']}")["data"]
    assert (danner["events"], danner["rounds"]) == (17, 49) and danner["summary"] == detail["summary"]
    assert listed["meta"]["pagination"]["total"] == len(listed["data"])
    assert {p["name"] for p in get(full_client, "/historical/players", season="2021-22")["data"]} == {
        "Abby Leighton", "Andrea Gomez Lloret", "Elle Rastvortseva", "Marina Mata", "Naomi Danner"}


def test_dataset_reports_coverage_including_seasons_without_data(full_client):
    data = get(full_client, "/dataset")["data"]
    coverage = data["coverage"]
    assert (coverage["first_season_with_data"], coverage["latest_season_with_data"]) == ("2021-22", "2024-25")
    labels = [s["label"] for s in coverage["seasons"]]
    assert labels[0] == "2021-22" and labels[-1] == coverage["current_season"]
    assert "2023-24" in coverage["missing_seasons"] and "2024-25" not in coverage["missing_seasons"]
    gap = next(s for s in coverage["seasons"] if s["label"] == "2023-24")
    assert (gap["data_granularity"], gap["in_database"]) == ("none", False)
    # This database was filled by calling the loaders' functions directly, so it has no load history.
    assert (data["version_basis"], data["load_history_available"], data["recent_loads"]) == ("source_documents", True, [])


# --- Input validation, missing records, empty data and database failures ---------------------------------------

@pytest.mark.parametrize(("path", "params", "code"), [
    ("/tournaments", {"season": "2025"}, "invalid_season"),
    ("/historical/events", {"season": "22-23"}, "invalid_season"),
    ("/players", {"season": ["2024-25", "2024-2025"]}, "invalid_season"),
    ("/players/0/summary", {}, "invalid_request"),
    ("/players/abc/trends", {}, "invalid_request"),
    ("/historical/players/-1", {}, "invalid_request"),
    ("/team/scoring", {"entry_type": "coach"}, "invalid_request"),
    ("/team/segments", {"player_id": "0"}, "invalid_request"),
    ("/tournaments/232994/holes", {"min_scores": "0"}, "invalid_request"),
    ("/courses/EB-USA-207/holes", {"min_scores": "1001"}, "invalid_request"),
    ("/tournaments/232994/scorecards", {"round_number": "11"}, "invalid_request"),
    ("/tournaments/bad id!/holes", {}, "invalid_request"),
    (f"/courses/{'X' * 41}/holes", {}, "invalid_request"),
    ("/historical/events/stanford-intercollegiate", {}, "invalid_request"),
    ("/historical/events/2022-10-21-Stanford", {}, "invalid_request"),
    ("/tournaments", {"seson": "2024-25"}, "unknown_parameter"),  # a typo must not return unfiltered data
    ("/health", {"verbose": "1"}, "unknown_parameter"),
    ("/players/1/summary", {"tournament_id": "232994"}, "unknown_parameter"),  # accepted elsewhere, not here
    ("/historical/events", {"limit": "0"}, "invalid_request"),
    ("/team/timeline", {"limit": "501"}, "invalid_request"),
    ("/team/timeline", {"offset": "-1"}, "invalid_request"),
    ("/team/timeline", {"dataset": "holes"}, "invalid_request"),
    ("/tournaments", {"order": "newest"}, "invalid_request"),
])
def test_invalid_input_is_rejected_with_details(client, path, params, code):
    error = get(client, path, 422, **params)["error"]
    assert error["code"] == code
    if code == "invalid_request":
        assert error["details"] and {"location", "message", "type"} <= set(error["details"][0])
    if code == "unknown_parameter":
        assert next(iter(params)) in error["message"] and "accepted:" in error["message"]


@pytest.mark.parametrize(("path", "params", "code"), [
    ("/players/999/summary", {}, "player_not_found"),
    ("/players/999/scoring", {}, "player_not_found"),
    ("/historical/players/999", {}, "player_not_found"),
    ("/team/segments", {"player_id": 999}, "player_not_found"),
    ("/tournaments/999999/team-results", {}, "tournament_not_found"),
    ("/tournaments/999999/scorecards", {}, "tournament_not_found"),
    ("/courses/NOPE-1/holes", {}, "course_not_found"),
    ("/historical/events/2019-01-01-no-such-event", {}, "historical_event_not_found"),
])
def test_missing_records_are_404(full_client, path, params, code):
    assert get(full_client, path, 404, **params)["error"]["code"] == code


def test_valid_filters_that_select_nothing_return_empty_results(full_client):
    assert get(full_client, "/tournaments", season="2021-22")["data"] == []  # hole-level only: see /historical/events
    assert get(full_client, "/historical/events", season="2024-25")["data"] == []
    assert get(full_client, "/historical/events", season="2019-20")["data"] == []


def test_an_empty_database_returns_empty_results_not_errors():
    with TestClient(create_app(memory_engine()), **LOCAL) as empty:
        assert get(empty, "/health")["status"] == "ok"
        assert get(empty, "/seasons")["data"] == [] and get(empty, "/seasons")["meta"]["data_version"] is None
        assert get(empty, "/tournaments")["data"] == [] and get(empty, "/historical/events")["data"] == []
        players = get(empty, "/players")["data"]
        assert players["players"] == [] and players["comparison"]["n_rounds"] == 0
        team = get(empty, "/team/results")["data"]
        assert team["n_tournaments"] == 0 and team["average_finish_percentile"]["status"] == "no_data"
        assert get(empty, "/team/scoring")["data"]["overall"]["average_to_par"]["status"] == "no_data"
        assert get(empty, "/team/segments")["data"]["n_rounds_used"] == 0
        assert get(empty, "/players/1/summary", 404)["error"]["code"] == "player_not_found"
        assert get(empty, "/historical/events/2022-10-21-stanford-intercollegiate", 404)["error"]["code"] == \
            "historical_event_not_found"
        timeline = get(empty, "/team/timeline")
        assert timeline["data"]["events"] == [] and timeline["data"]["seasons"] == []
        assert timeline["data"]["overall"]["n_events"] == 0
        assert timeline["data"]["overall"]["average_round_vs_field"]["status"] == "no_data"
        assert timeline["meta"]["pagination"] == {"limit": 100, "offset": 0, "total": 0, "returned": 0}
        assert get(empty, "/historical/players")["data"] == []
        status = get(empty, "/dataset")["data"]
        assert (status["data_version"], status["version_basis"], status["recent_loads"]) == (None, "none", [])
        assert status["coverage"]["seasons"] == [] and status["coverage"]["current_season"]


def test_unreachable_database_returns_503_without_details(tmp_path):
    missing = tmp_path / "no-such-directory" / "asa.db"
    with TestClient(create_app(create_engine(f"sqlite:///{missing}")), **LOCAL) as broken:
        health = broken.get("/api/v1/health")
        assert health.status_code == 503 and health.json() == {"status": "degraded", "database": "unavailable",
                                                               "api_version": API_VERSION}
        for path in ("/seasons", "/historical/events", "/players/1/summary"):
            response = broken.get(f"/api/v1{path}")
            assert response.status_code == 503 and response.json() == {"error": {
                "code": "database_unavailable", "message": "the database could not be reached or queried",
                "request_id": response.headers["x-request-id"]}}
            assert "no-such-directory" not in response.text


def test_a_failing_query_returns_503_without_its_message(client, monkeypatch):
    def fail(*args, **kwargs):
        raise OperationalError("SELECT secret_table", {}, Exception("password=hunter2 host=db.internal.example"))

    monkeypatch.setattr("asa_golf.api.routes.list_historical_events", fail)
    response = client.get("/api/v1/historical/events")
    assert response.status_code == 503 and response.json()["error"]["code"] == "database_unavailable"
    assert not any(secret in response.text for secret in ("hunter2", "db.internal", "secret_table"))


def test_postgres_connection_failures_do_not_leak_the_connection_string():
    # A made-up credential; nothing listens on port 1, so the connection is refused at once.
    url = URL.create("postgresql+psycopg", username="asa_user", password="s3cr3t-pw", host="127.0.0.1", port=1,
                     database="asa_db", query={"connect_timeout": "3"})
    with TestClient(create_app(create_engine(url)), **LOCAL) as broken:
        for path in ("/health", "/seasons", "/historical/events"):
            response = broken.get(f"/api/v1{path}")
            assert response.status_code == 503
            assert not any(part in response.text for part in ("s3cr3t-pw", "asa_user", "asa_db", "127.0.0.1"))
