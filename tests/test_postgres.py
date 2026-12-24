"""Integration tests on PostgreSQL, the production database engine (Neon).

The SQLite tests do not show that the migrations, constraints and read-only transactions behave the same way
on PostgreSQL. These tests need a disposable database in ASA_GOLF_TEST_DATABASE_URL and are skipped otherwise.
"""

import json
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from role_sql import data_api_revocation, statements
from sqlalchemy import create_engine, delete, func, inspect, select, text, update
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from asa_golf.api import create_app
from asa_golf.api.database import open_read_only_session
from asa_golf.loads import LOCK_KEY, LoadInProgress, LoadOutcome, run_load
from asa_golf.clippd import parse_team_results, parse_tournament, read_board
from asa_golf.historical.load import load_all
from asa_golf.ingest import ingest_team_results, ingest_tournament, load_roster, register_source
from asa_golf.models import Base, HistEvent, HistPlayerResult, HoleScore, RoundScore, TeamResult, TeamRoundResult
from asa_golf.report import main as report_main

pytestmark = pytest.mark.postgres

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "data/raw/clippd/234273_2025_big_west_women_team.html",
         ROOT / "data/raw/clippd/232994_2025_thompson_invitational_team.html"]
ROSTER = ROOT / "data/roster/ucdavis_womens_golf_2024-25.json"
LOCAL = {"base_url": "http://127.0.0.1:8000", "client": ("127.0.0.1", 50000)}
LOADED_COUNTS = {
    "season": 1, "source_document": 2, "tournament": 2, "course": 2, "tournament_round": 6, "hole_par_yards": 108,
    "player": 5, "roster_membership": 5, "round_score": 30, "hole_score": 540, "school_team": 22, "team_result": 26,
    "team_round_result": 78,
    **{name: 0 for name in Base.metadata.tables if name.startswith("hist_")},  # Clippd ingest never writes these
    "data_load": 0,  # only the command-line loaders record loads; these tests call the ingest functions directly
}


@pytest.fixture
def migrated(empty_postgres: Engine, alembic_config) -> Engine:
    command.upgrade(alembic_config, "head")
    return empty_postgres


def ingest_pages(engine: Engine) -> None:
    roster = load_roster(ROSTER)
    with Session(engine) as session, session.begin():
        for page in PAGES:
            board = read_board(page)
            data, source = parse_tournament(board), register_source(session, page, board)
            ingest_tournament(session, data, roster, source)
            ingest_team_results(session, data, parse_team_results(board), source)


def table_counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as connection:
        return {name: connection.scalar(select(func.count()).select_from(table))
                for name, table in Base.metadata.tables.items()}


def test_migrations_build_the_model_schema_and_downgrade_cleanly(empty_postgres, alembic_config):
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)  # raises when the migrated schema and the models differ
    assert set(inspect(empty_postgres).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}

    command.downgrade(alembic_config, "base")
    assert set(inspect(empty_postgres).get_table_names()) == {"alembic_version"}

    command.upgrade(alembic_config, "head")
    command.check(alembic_config)


def test_ingest_is_idempotent_and_keeps_team_result_ids(migrated):
    ingest_pages(migrated)
    assert table_counts(migrated) == LOADED_COUNTS
    with Session(migrated) as session:
        team_ids = sorted(session.scalars(select(TeamResult.id)))

    ingest_pages(migrated)
    assert table_counts(migrated) == LOADED_COUNTS
    with Session(migrated) as session:
        assert sorted(session.scalars(select(TeamResult.id))) == team_ids


def test_constraints_are_enforced(migrated):
    ingest_pages(migrated)
    with Session(migrated) as session:
        score_id = session.scalar(select(RoundScore.id).limit(1))
        with pytest.raises(IntegrityError, match="ck_strokes_range"):
            session.execute(update(HoleScore).where(HoleScore.round_score_id == score_id).values(strokes=0))
        session.rollback()

        team = session.scalars(select(TeamResult).limit(1)).one()
        # Round 9 does not exist, so the composite key to tournament_round rejects it.
        session.add(TeamRoundResult(team_result_id=team.id, tournament_id=team.tournament_id, round_number=9,
                                    strokes=300, to_par=12))
        with pytest.raises(IntegrityError, match="team_round_result"):
            session.flush()


def test_report_reads_postgres_in_a_read_only_transaction(migrated, tmp_path):
    ingest_pages(migrated)
    output = tmp_path / "report.json"
    report_main(["--season", "2024-25", "--format", "json", "--output", str(output)])
    scope = json.loads(output.read_text(encoding="utf-8"))["scope"]
    assert (scope["n_rounds"], scope["n_holes"], scope["n_team_results"]) == (30, 540, 26)

    with Session(migrated) as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        with pytest.raises(DBAPIError, match="read-only transaction"):
            session.execute(delete(HoleScore))
    assert table_counts(migrated)["hole_score"] == 540


def test_api_reads_postgres_through_read_only_sessions(migrated):
    ingest_pages(migrated)
    with TestClient(create_app(migrated), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/v1/health").json()["database"] == "ok"
        tournaments = client.get("/api/v1/tournaments").json()["data"]
        assert [(t["tournament_id"], t["uc_davis_finish"]) for t in tournaments] == [("232994", "T11"), ("234273", "2")]

    session = open_read_only_session(migrated)
    try:
        with pytest.raises(DBAPIError, match="read-only transaction"):
            session.execute(delete(HoleScore))
    finally:
        session.close()
    assert table_counts(migrated)["hole_score"] == 540


def test_historical_load_is_idempotent_and_needs_roster_membership(migrated):
    ingest_pages(migrated)  # the 2024-25 data must be untouched by the historical load
    before = table_counts(migrated)
    for _ in range(2):
        with Session(migrated) as session, session.begin():
            outcomes = load_all(session, ROOT)
    counts = table_counts(migrated)
    assert sum(o.startswith("loaded") for _, o, _ in outcomes) == 17
    assert (counts["hist_event"], counts["hist_team_result"], counts["hist_unresolved_player_result"]) == (17, 244, 8)
    assert {t: counts[t] for t in ("round_score", "hole_score", "team_result", "tournament")} == \
        {t: before[t] for t in ("round_score", "hole_score", "team_result", "tournament")}

    with Session(migrated) as session:
        event = session.scalars(select(HistEvent).limit(1)).one()
        # A player with no roster membership in the event's season is rejected by the database itself.
        session.add(HistPlayerResult(hist_event_id=event.id, season_id=event.season_id, player_id=999999,
                                     name_as_printed="Nobody", identity_basis="roster_name", entry_type="team",
                                     review_status="validated"))
        with pytest.raises(IntegrityError, match="roster_membership"):
            session.flush()


def load_everything(engine: Engine) -> None:
    ingest_pages(engine)
    with Session(engine) as session, session.begin():
        load_all(session, ROOT)


def test_historical_api_on_postgres(migrated):
    load_everything(migrated)
    with TestClient(create_app(migrated), **LOCAL) as client:
        seasons = {s["label"]: s for s in client.get("/api/v1/seasons").json()["data"]}
        assert [(label, s["data_granularity"], s["historical_events"]) for label, s in seasons.items()] == [
            ("2021-22", "round_totals", 10), ("2022-23", "round_totals", 7), ("2024-25", "hole_level", 0)]
        assert len(client.get("/api/v1/historical/events").json()["data"]) == 17
        gunrock = client.get("/api/v1/historical/events/2022-02-28-gunrock-invitational").json()["data"]
        assert [(t["school_name"], t["total_strokes"], t["rounds_sum"]) for t in gunrock["teams"] if t["total_minus_rounds"]] \
            == [("Sacramento State", 866, 865)]
        danner = next(p for p in client.get("/api/v1/players").json()["data"]["players"] if p["name"] == "Naomi Danner")
        summary = client.get(f"/api/v1/historical/players/{danner['player_id']}").json()["data"]["summary"]
        assert (summary["n_events"], summary["n_rounds"], summary["scoring_average"]["status"]) == (17, 49, "ok")


def test_load_history_on_postgres(migrated):
    def historical(session: Session) -> LoadOutcome:
        outcomes = load_all(session, ROOT)
        return LoadOutcome(len(outcomes), sum(o.startswith("loaded") for _, o, _ in outcomes))

    def fail(session: Session) -> LoadOutcome:
        raise ValueError("a record failed validation")

    ingest_pages(migrated)
    first, second = run_load(migrated, "historical", historical), run_load(migrated, "historical", historical)
    assert (first.status, first.changed, second.changed, second.fingerprint) == ("succeeded", True, False, first.fingerprint)
    with pytest.raises(ValueError):
        run_load(migrated, "historical", fail)
    with TestClient(create_app(migrated), **LOCAL) as client:
        status = client.get("/api/v1/dataset").json()["data"]
    assert [load["status"] for load in status["recent_loads"]] == ["failed", "succeeded", "succeeded"]
    assert (status["version_basis"], status["last_change"]["load_id"]) == ("load_history", first.load_id)
    assert table_counts(migrated)["hist_event"] == 17


def test_a_reload_from_a_client_in_another_time_zone_is_not_a_change(migrated, postgres_url):
    """PostgreSQL returns timestamps in the session's TimeZone. The fingerprint must not depend on it, or a reload from
    another machine (or onto a restored backup on another server) would be recorded as a data change."""
    def historical(session: Session) -> LoadOutcome:
        outcomes = load_all(session, ROOT)
        return LoadOutcome(len(outcomes), sum(o.startswith("loaded") for _, o, _ in outcomes))

    ingest_pages(migrated)
    engines = [create_engine(postgres_url, connect_args={"options": f"-c timezone={zone}"})
               for zone in ("UTC", "America/Los_Angeles")]
    try:
        first, second = (run_load(engine, "historical", historical) for engine in engines)
        with engines[1].connect() as connection:
            assert connection.scalar(text("SHOW timezone")) == "America/Los_Angeles"
    finally:
        for engine in engines:
            engine.dispose()
    assert (first.changed, second.changed, second.fingerprint) == (True, False, first.fingerprint)


def test_the_documented_data_api_revocation_removes_every_grant(migrated):
    """Neon's Data API grants its `authenticated` role read and write access to public; the documented SQL removes it."""
    with migrated.begin() as connection:
        created = not connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'authenticated'"))
        if created:
            connection.execute(text("CREATE ROLE authenticated NOLOGIN"))
        owner = connection.scalar(text("SELECT current_user"))
        connection.execute(text("GRANT USAGE ON SCHEMA public TO authenticated"))  # what enabling the Data API does
        connection.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated"))
        connection.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO authenticated"))
    try:
        with migrated.begin() as connection:
            for statement in data_api_revocation(owner):
                connection.execute(text(statement))
            connection.execute(text("CREATE TABLE later_table (id int)"))  # default privileges no longer apply
            access = connection.execute(text(
                "SELECT count(*) FILTER (WHERE has_table_privilege('authenticated', quote_ident(tablename), 'SELECT')), "
                "count(*) FILTER (WHERE has_table_privilege('authenticated', quote_ident(tablename), "
                "'INSERT,UPDATE,DELETE,TRUNCATE')) FROM pg_tables WHERE schemaname = 'public'")).one()
            assert tuple(access) == (0, 0)
            assert connection.scalar(text("SELECT has_schema_privilege('authenticated', 'public', 'USAGE')")) is False
            assert connection.scalar(text(
                "SELECT count(*) FROM pg_default_acl WHERE defaclacl::text LIKE '%authenticated%'")) == 0
            connection.execute(text("DROP TABLE later_table"))
    finally:
        with migrated.begin() as connection:
            connection.execute(text("DROP OWNED BY authenticated"))
            if created:
                connection.execute(text("DROP ROLE authenticated"))


def test_only_one_load_runs_at_a_time(migrated):
    def nothing(session: Session) -> LoadOutcome:
        return LoadOutcome(0, 0)

    with migrated.connect() as other_loader, other_loader.begin():
        other_loader.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
        with pytest.raises(LoadInProgress):
            run_load(migrated, "historical", nothing)
    assert table_counts(migrated)["data_load"] == 0  # the refused load changed and recorded nothing
    assert run_load(migrated, "historical", nothing).status == "succeeded"


# The documented role, under a name of its own: roles belong to the whole server, and the end-to-end database on a
# developer's server may already grant to the documented name.
ROLE = "asa_golf_api_readonly_pytest"


def drop_role(connection: Connection) -> None:
    if connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": ROLE}):
        connection.execute(text(f"DROP OWNED BY {ROLE}"))  # also revokes its database privileges
        connection.execute(text(f"DROP ROLE {ROLE}"))


def test_the_documented_read_only_role_reads_everything_and_writes_nothing(migrated, postgres_url):
    load_everything(migrated)
    password = "test-only-password"
    with migrated.begin() as connection:
        drop_role(connection)  # left over from an interrupted run
        for statement in statements(make_url(postgres_url).database or "", password, ROLE):
            connection.execute(text(statement))
    role_engine = create_engine(make_url(postgres_url).set(username=ROLE, password=password))
    try:
        with role_engine.connect() as connection:
            assert connection.scalar(text("SHOW default_transaction_read_only")) == "on"
            assert connection.scalar(text("SHOW statement_timeout")) == "10s"
            privileges = connection.execute(text(
                "SELECT tablename, has_table_privilege(:role, quote_ident(tablename), 'SELECT'), "
                "has_table_privilege(:role, quote_ident(tablename), 'INSERT,UPDATE,DELETE,TRUNCATE') "
                "FROM pg_tables WHERE schemaname = 'public'"), {"role": ROLE}).all()
            assert {table for table, can_read, _ in privileges if can_read} == set(Base.metadata.tables)
            assert "alembic_version" in {table for table, _, _ in privileges}
            assert not [table for table, _, can_write in privileges if can_write]
            assert connection.scalar(text("SELECT has_schema_privilege(:role, 'public', 'CREATE')"), {"role": ROLE}) is False
        with role_engine.connect() as connection, pytest.raises(DBAPIError):
            connection.execute(text("DELETE FROM hole_score"))
        with TestClient(create_app(role_engine), **LOCAL) as client:
            for path in ("/health", "/seasons", "/players", "/team/results", "/historical/events",
                         "/historical/events/2023-02-27-the-causeway-invitational", "/team/timeline",
                         "/historical/players", "/dataset"):
                assert client.get(f"/api/v1{path}").status_code == 200, path
            assert client.get("/api/v1/dataset").json()["data"]["load_history_available"] is True
        # Neon until the PM authorizes the grant: the migration has run, but the role cannot read data_load.
        with migrated.begin() as connection:
            connection.execute(text(f"REVOKE SELECT ON data_load FROM {ROLE}"))
        with TestClient(create_app(role_engine), **LOCAL) as client:
            status = client.get("/api/v1/dataset").json()["data"]
            assert (status["load_history_available"], status["version_basis"]) == (False, "source_documents")
            assert client.get("/api/v1/seasons").json()["meta"]["data_version"] == status["data_version"]
    finally:
        role_engine.dispose()
        with migrated.begin() as connection:
            drop_role(connection)
    assert table_counts(migrated)["hole_score"] == 540
