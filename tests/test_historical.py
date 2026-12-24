"""Historical round-total records: reproducible parsing, validation, review decisions and loading."""

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from asa_golf.historical.load import (
    DECISIONS_FILE,
    Decision,
    Pending,
    Record,
    check_duplicates,
    load_all,
    plan_event,
    read_records,
)
from asa_golf.historical.pdf_records import OUTPUT_DIR, Identities, generate
from asa_golf.historical.schedule import schedule_file, schedule_rows
from asa_golf.models import (
    Base,
    HistEvent,
    HistPlayerResult,
    HistPlayerRound,
    HistTeamResult,
    HistTeamRound,
    HistUnresolvedPlayerResult,
    Player,
    RoundScore,
)
from asa_golf.queries import load_player_rounds

ROOT = Path(__file__).resolve().parents[1]
HELD = {"Linette Jun", "Alexandra Tomita"}
APPROVED = {"2022-02-14-the-show", "2022-02-28-gunrock-invitational", "2023-02-27-the-causeway-invitational"}


def sqlite_engine() -> Engine:
    engine = create_engine("sqlite://")
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture(scope="module")
def loaded():
    """The 2021-23 records loaded into an in-memory database with the committed review decisions."""
    engine = sqlite_engine()
    with Session(engine) as session:
        outcomes = load_all(session, ROOT)
        session.commit()
        yield session, outcomes


def record(slug: str) -> Record:
    return next(r for _, r, _ in read_records(ROOT) if r.slug == slug)


def test_records_regenerate_byte_for_byte_from_the_saved_pdfs(tmp_path):
    assert generate(ROOT, tmp_path) == 0  # 0 also means the competitor-name privacy audit passed
    committed = sorted(p.relative_to(ROOT / OUTPUT_DIR) for p in (ROOT / OUTPUT_DIR).rglob("*") if p.is_file())
    assert committed == sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file())
    assert len([p for p in committed if p.suffix == ".json" and p.parent.name]) == 17
    for path in committed:
        assert (tmp_path / path).read_bytes() == (ROOT / OUTPUT_DIR / path).read_bytes(), path


def test_every_record_has_an_explicit_outcome(loaded):
    _, outcomes = loaded
    assert len(outcomes) == 17
    assert not [slug for slug, outcome, _ in outcomes if outcome == "pending_review"]
    assert sum(outcome == "loaded (validated)" for _, outcome, _ in outcomes) == 9
    assert sum(outcome == "loaded (reviewed)" for _, outcome, _ in outcomes) == 8


def test_loaded_rows_match_the_records(loaded):
    session, _ = loaded
    records = [r for _, r, _ in read_records(ROOT)]
    resolved = [p for r in records for p in r.uc_davis_players if p.canonical_name is not None]
    held = [p for r in records for p in r.uc_davis_players if p.canonical_name is None]
    expected = {
        HistEvent: len(records),
        HistTeamResult: sum(len(r.teams) for r in records),
        HistTeamRound: sum(len(r.teams) * r.rounds for r in records),
        HistPlayerResult: len(resolved),
        HistPlayerRound: sum(len(p.recorded.rounds) for p in resolved),
        HistUnresolvedPlayerResult: len(held),
    }
    assert {m.__tablename__: session.scalar(select(func.count()).select_from(m)) for m in expected} == \
        {m.__tablename__: n for m, n in expected.items()}
    assert (expected[HistEvent], expected[HistTeamResult], expected[HistPlayerResult], expected[HistUnresolvedPlayerResult]) \
        == (17, 244, 81, 8)


def test_alias_maps_marina_mata_and_keeps_the_printed_name(loaded):
    session, _ = loaded
    rows = session.execute(
        select(HistPlayerResult.name_as_printed, HistPlayerResult.identity_basis, HistEvent.slug)
        .join(Player, Player.id == HistPlayerResult.player_id).join(HistEvent, HistEvent.id == HistPlayerResult.hist_event_id)
        .where(Player.full_name == "Marina Mata", HistEvent.slug == "2023-02-06-the-valley-invitational")).all()
    assert rows == [("Marina Mata De La Barata *", "alias", "2023-02-06-the-valley-invitational")]
    assert session.scalar(select(func.count()).select_from(Player).where(Player.full_name.like("%Barata%"))) == 0


def test_held_identities_stay_out_of_the_player_tables(loaded):
    session, _ = loaded
    held = session.execute(select(HistUnresolvedPlayerResult.name_as_printed, HistUnresolvedPlayerResult.hold_reason)).all()
    assert sorted({name.rstrip(" *").lstrip("*") for name, _ in held}) == sorted(HELD) and len(held) == 8
    assert all("project manager" in reason for _, reason in held)
    assert not session.scalars(select(Player.full_name).where(Player.full_name.in_(HELD))).all()
    # Their scores still count in the official UC Davis team results, which are kept.
    events_with_held = select(HistUnresolvedPlayerResult.hist_event_id)
    assert session.scalar(select(func.count()).select_from(HistTeamResult)
                          .where(HistTeamResult.is_uc_davis, HistTeamResult.hist_event_id.in_(events_with_held))) == 5


def test_round_totals_never_reach_hole_level_data(loaded):
    session, _ = loaded
    assert session.scalar(select(func.count()).select_from(RoundScore)) == 0
    assert load_player_rounds(session) == []


def test_loading_twice_changes_nothing():
    engine = sqlite_engine()

    def load_and_snapshot():
        with Session(engine) as session:
            load_all(session, ROOT)
            session.commit()
            return {model.__tablename__: sorted(session.scalars(select(model.id)))
                    for model in (HistEvent, HistTeamResult, HistPlayerResult, HistUnresolvedPlayerResult, Player)}

    first = load_and_snapshot()
    assert load_and_snapshot() == first and len(first["hist_event"]) == 17


def team_rows(session: Session, slug: str) -> list[tuple]:
    return session.execute(
        select(HistTeamResult.listing_order, HistTeamResult.school_name_reported, HistTeamResult.school_team_id,
               HistTeamResult.total_strokes, HistTeamResult.review_status, HistTeamResult.review_note, HistTeamResult.id)
        .join(HistEvent, HistEvent.id == HistTeamResult.hist_event_id).where(HistEvent.slug == slug)
        .order_by(HistTeamResult.listing_order)).all()


def round_strokes(session: Session, team_result_id: int) -> list[int | None]:
    return list(session.scalars(select(HistTeamRound.strokes).where(HistTeamRound.hist_team_result_id == team_result_id)
                                .order_by(HistTeamRound.round_number)))


def test_approved_decisions_keep_every_source_value(loaded):
    session, _ = loaded
    gunrock = [t for t in team_rows(session, "2022-02-28-gunrock-invitational") if t[1] == "Sacramento State"]
    assert [(t[3], t[4]) for t in gunrock] == [(866, "source_discrepancy")]  # the printed total, not 865
    assert round_strokes(session, gunrock[0][6]) == [285, 292, 288]
    assert "866" in gunrock[0][5] and "865" in gunrock[0][5]  # the note records the one-stroke discrepancy
    others = [t for t in team_rows(session, "2022-02-28-gunrock-invitational") if t[1] != "Sacramento State"]
    assert {t[4] for t in others} == {"validated"}

    causeway = team_rows(session, "2023-02-27-the-causeway-invitational")
    california = [t for t in causeway if t[1] == "California"]
    assert [t[0] for t in california] == [3, 6] and [t[2] for t in california] == [None, None]
    assert {len(round_strokes(session, t[6])) for t in causeway} == {1}

    show = session.scalars(select(HistEvent).where(HistEvent.slug == "2022-02-14-the-show")).one()
    ucd = next(t for t in team_rows(session, show.slug) if t[1] == "UC Davis")
    players = session.scalars(select(HistPlayerResult.id).where(HistPlayerResult.hist_event_id == show.id)).all()
    by_round = [sum(session.scalars(select(HistPlayerRound.strokes).where(
        HistPlayerRound.hist_player_result_id.in_(players), HistPlayerRound.round_number == n))) for n in (1, 2, 3)]
    assert len(players) == 4 and by_round == round_strokes(session, ucd[6]) == [305, 301, 322]
    assert show.review_status == "reviewed" and "best4_cannot_verify: accept" in (show.review_note or "")


def test_each_review_item_needs_its_own_decision(tmp_path):
    decisions = json.loads((ROOT / DECISIONS_FILE).read_text())
    approved = [d for d in decisions["decisions"] if d["slug"] in APPROVED]
    assert len(approved) == 4

    def outcomes_with(chosen: list[dict]) -> dict[str, str]:
        path = tmp_path / "decisions.json"
        path.write_text(json.dumps({**decisions, "decisions": chosen}))
        with Session(sqlite_engine()) as session:
            return {slug: outcome for slug, outcome, _ in load_all(session, ROOT, decisions_file=path)}

    without = [d for d in decisions["decisions"] if d["slug"] not in APPROVED]
    assert {slug for slug, o in outcomes_with(without).items() if o == "pending_review"} == APPROVED
    # A keep_as_printed decision covers only the school it names, and a duplicate name must be named to be accepted.
    misnamed = [{**d, "subjects": ["Fresno State"]} if d["code"] in ("rounds_sum_mismatch", "duplicate_team_name") else d
                for d in decisions["decisions"]]
    assert {slug for slug, o in outcomes_with(misnamed).items() if o == "pending_review"} == {
        "2022-02-28-gunrock-invitational", "2023-02-27-the-causeway-invitational"}


def test_inconsistent_scores_and_unknown_identities_stay_pending():
    identities = Identities.load(ROOT, ["2021-22", "2022-23"])
    good = record("2022-03-21-fresno-state-classic")
    assert not isinstance(plan_event(good, Path("x"), "0" * 64, identities, []), Pending)

    data = good.model_dump()
    player = next(p for p in data["uc_davis_players"] if p["entry_type"] == "team_lineup")
    player["recorded"]["rounds"][0] -= 1  # the round no longer adds up to the total or the team score
    pending = plan_event(Record.model_validate(data), Path("x"), "0" * 64, identities, [])
    assert isinstance(pending, Pending) and any("rounds add to" in r for r in pending.reasons)

    held = record("2021-09-27-the-molly-collegiate-invitational")
    assert isinstance(plan_event(held, Path("x"), "0" * 64, identities, []), Pending)
    wrong_name = Decision(slug=held.slug, code="uc_davis_name_not_on_roster", action="hold_unresolved",
                          subjects=["Someone Else"], decided_by="test", decided_on="2026-12-18",
                          justification="a decision that names the wrong player")
    assert isinstance(plan_event(held, Path("x"), "0" * 64, identities, [wrong_name]), Pending)


def test_duplicate_records_are_rejected():
    records = read_records(ROOT)
    assert check_duplicates(records) == []
    problems = check_duplicates([*records, records[0]])
    assert any(p.startswith("PDF") for p in problems) and any(p.startswith("slug") for p in problems)


def test_schedule_rows_read_pages_without_tournament_wrappers():
    def rows(season: str) -> list[dict]:
        return schedule_rows((ROOT / schedule_file(season)).read_text(encoding="utf-8"))

    season_2025 = rows("2025-26")  # one wrapper for the whole season: parse_schedule would merge every event
    assert len(season_2025) == 23 and season_2025[-1]["row_name"] == "Big West Championships"
    assert season_2025[0]["date"] == "2025-09-15" and season_2025[0]["result"] == "10th out of 16"
    season_2026 = rows("2026-27")
    played, scheduled = season_2026[:9], season_2026[9:]
    assert all(r["date"] and r["result"] for r in played)
    assert season_2026[1]["result"] == "7th Of 17 (286-299-296 - 881, +17)"
    assert all(r["date"] is None and r["result"] is None and r["date_label"] for r in scheduled)
