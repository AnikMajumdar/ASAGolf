"""Load history: every loader run is recorded, identical reloads are not changes, and the API's data version only
moves when the data changes. The added season rows below are synthetic test data, used only in these tests."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from asa_golf.api import create_app
from asa_golf.clippd import parse_team_results, parse_tournament, read_board
from asa_golf.historical.load import load_all
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.loads import INTERRUPTED, LoadHistoryMissing, LoadOutcome, dataset_fingerprint, main, run_load
from asa_golf.models import Base, DataLoad, RoundScore, Season

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "data/raw/clippd/234273_2025_big_west_women_team.html",
         ROOT / "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
LOCAL = {"base_url": "http://127.0.0.1:8000", "client": ("127.0.0.1", 50000)}


@pytest.fixture
def engine(tmp_path) -> Engine:
    """A file database, so the recorder's own connections are separate connections, as on PostgreSQL."""
    engine = create_engine(f"sqlite:///{tmp_path / 'asa.db'}")
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def load_historical(session: Session) -> LoadOutcome:
    outcomes = load_all(session, ROOT)
    return LoadOutcome(len(outcomes), sum(o.startswith("loaded") for _, o, _ in outcomes),
                       [{"source": slug, "outcome": outcome} for slug, outcome, _ in outcomes])


def ingest_2025(session: Session) -> LoadOutcome:
    roster = load_roster(ROOT / "data/roster/ucdavis_womens_golf_2024-25.json")
    for page in PAGES:
        board = read_board(page)
        data, source = parse_tournament(board), register_source(session, page, board)
        ingest_tournament(session, data, roster, source)
        ingest_team_results(session, data, parse_team_results(board), source)
    return LoadOutcome(len(PAGES), len(PAGES))


def loads(engine: Engine) -> list[DataLoad]:
    with Session(engine) as session:
        return list(session.scalars(select(DataLoad).order_by(DataLoad.id)))


def dataset(engine: Engine) -> dict:
    with TestClient(create_app(engine), **LOCAL) as client:
        response = client.get("/api/v1/dataset")
        assert response.status_code == 200, response.text
        return response.json()


def test_an_identical_reload_is_recorded_but_is_not_a_change(engine):
    first = run_load(engine, "historical", load_historical)
    second = run_load(engine, "historical", load_historical)
    assert (first.status, first.changed, first.outcome.sources_loaded) == ("succeeded", True, 17)
    assert (second.status, second.changed, second.fingerprint) == ("succeeded", False, first.fingerprint)
    recorded = loads(engine)
    assert [(r.loader, r.status, r.changed, r.sources_total, r.sources_loaded) for r in recorded] == [
        ("historical", "succeeded", True, 17, 17), ("historical", "succeeded", False, 17, 17)]
    assert recorded[1].detail["drift"] is False and len(recorded[1].detail["sources"]) == 17

    status = dataset(engine)
    assert status["meta"]["data_version"] == status["data"]["data_version"]
    data = status["data"]
    assert (data["version_basis"], data["load_history_available"], data["dataset_fingerprint"]) == (
        "load_history", True, first.fingerprint)
    assert data["last_change"]["load_id"] == recorded[0].id and data["last_successful_load"]["load_id"] == recorded[1].id
    assert [load["load_id"] for load in data["recent_loads"]] == [recorded[1].id, recorded[0].id]
    assert not {"detail", "error", "dataset_fingerprint"} & set(data["recent_loads"][0])


def test_reingesting_the_same_pages_is_not_a_change_although_round_ids_are_recreated(engine):
    first = run_load(engine, "clippd", ingest_2025)
    with Session(engine) as session:
        ids_before = set(session.scalars(select(RoundScore.id)))
    second = run_load(engine, "clippd", ingest_2025)
    with Session(engine) as session:
        ids_after = set(session.scalars(select(RoundScore.id)))
    assert ids_before and ids_before != ids_after  # the full ingest replaced every round
    assert (first.changed, second.changed, second.fingerprint) == (True, False, first.fingerprint)


def test_the_data_version_moves_only_when_the_data_changes(engine):
    run_load(engine, "historical", load_historical)
    version = dataset(engine)["data"]["data_version"]
    run_load(engine, "historical", load_historical)
    assert dataset(engine)["data"]["data_version"] == version

    def add_season(session: Session) -> LoadOutcome:
        session.add(Season(label="2030-31", start_year=2030))  # synthetic test row
        return LoadOutcome(1, 1)

    changed = run_load(engine, "historical", add_season)
    data = dataset(engine)["data"]
    assert changed.changed and data["data_version"] > version and data["last_change"]["load_id"] == loads(engine)[-1].id


def test_a_failed_load_is_recorded_and_rolls_back_its_data(engine):
    run_load(engine, "historical", load_historical)
    before = dataset(engine)["data"]

    def fail(session: Session) -> LoadOutcome:
        session.add(Season(label="2030-31", start_year=2030))  # synthetic test row, rolled back
        raise ValueError("record 2030-01-01-x is invalid")

    with pytest.raises(ValueError):
        run_load(engine, "historical", fail)
    failed = loads(engine)[-1]
    assert (failed.status, failed.changed, failed.dataset_fingerprint, failed.error) == (
        "failed", False, None, "ValueError: record 2030-01-01-x is invalid")
    assert failed.finished_at is not None
    with Session(engine) as session:
        assert session.scalar(select(Season).where(Season.label == "2030-31")) is None
    after = dataset(engine)["data"]
    assert after["data_version"] == before["data_version"] and after["recent_loads"][0]["status"] == "failed"


def test_a_load_that_skips_sources_is_partial(engine):
    result = run_load(engine, "historical", lambda session: LoadOutcome(3, 2, [{"source": "x", "outcome": "pending_review"}]))
    assert (result.status, loads(engine)[-1].status) == ("partial", "partial")


def test_a_change_made_outside_a_loader_is_recorded_by_the_next_load(engine):
    run_load(engine, "historical", load_historical)
    with engine.begin() as connection:  # a manual fix, outside any loader
        connection.execute(text("UPDATE hist_event SET review_note = 'edited by hand' WHERE slug = '2021-09-19-badger-invitational'"))
    result = run_load(engine, "historical", lambda session: LoadOutcome(0, 0))
    assert result.changed and loads(engine)[-1].detail["drift"] is True


def test_a_dry_run_is_not_recorded_and_changes_nothing(engine):
    with Session(engine) as session:
        empty = dataset_fingerprint(session)
    result = run_load(engine, "historical", load_historical, dry_run=True)
    assert result.load_id is None and result.changed and loads(engine) == []
    with Session(engine) as session:
        assert dataset_fingerprint(session) == empty


def test_loading_needs_the_load_history_table(engine):
    DataLoad.__table__.drop(engine)
    with pytest.raises(LoadHistoryMissing, match="alembic upgrade head"):
        run_load(engine, "historical", load_historical)


def test_without_load_history_the_api_falls_back_to_ingestion_times(engine):
    with Session(engine) as session:
        ingest_2025(session)
        session.commit()
    DataLoad.__table__.drop(engine)  # as on a database whose role cannot read it, or before the migration
    data = dataset(engine)["data"]
    assert (data["load_history_available"], data["version_basis"], data["recent_loads"]) == (False, "source_documents", [])
    assert data["data_version"] is not None and data["last_change"] is None
    with TestClient(create_app(engine), **LOCAL) as client:
        for path in ("/seasons", "/tournaments", "/team/timeline", "/players"):
            assert client.get(f"/api/v1{path}").status_code == 200, path


def leave_a_load_running(engine: Engine) -> None:
    """What a loader process that dies mid-load leaves behind."""
    with engine.begin() as connection:
        connection.execute(insert(DataLoad).values(loader="historical", status="running", sources_total=0,
                                                   sources_loaded=0, changed=False, started_at=datetime.now(timezone.utc)))


def test_a_load_left_running_by_a_stopped_loader_is_resolved_by_the_next_load(engine):
    leave_a_load_running(engine)
    assert dataset(engine)["data"]["recent_loads"][0]["status"] == "running"
    run_load(engine, "historical", load_historical)
    stale, latest = loads(engine)
    assert (stale.status, stale.error, stale.finished_at is not None, stale.changed) == ("failed", INTERRUPTED, True, False)
    assert (latest.status, latest.changed) == ("succeeded", True)


def test_the_load_history_command_shows_operators_the_error_text(engine, monkeypatch, capsys):
    run_load(engine, "historical", load_historical)

    def fail(session: Session) -> LoadOutcome:
        raise ValueError("record 2030-01-01-x is invalid")

    with pytest.raises(ValueError):
        run_load(engine, "historical", fail)
    leave_a_load_running(engine)
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    main(["--recent", "5", "--resolve-interrupted"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "resolved 1 interrupted load(s)"
    assert [line.split()[2] for line in lines[1:]] == ["failed", "failed", "succeeded"]
    assert INTERRUPTED in lines[1] and "ValueError: record 2030-01-01-x is invalid" in lines[2]
