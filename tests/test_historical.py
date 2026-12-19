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
from asa_golf.models import (
    Base,
    HistEvent,
    HistPlayerResult,
    HistTeamResult,
    HistUnresolvedPlayerResult,
    Player,
    RoundScore,
)
from asa_golf.queries import load_player_rounds

ROOT = Path(__file__).resolve().parents[1]
HELD = {"Linette Jun", "Alexandra Tomita"}
PENDING = {"2022-02-14-the-show", "2022-02-28-gunrock-invitational", "2023-02-27-the-causeway-invitational"}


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
    assert {slug for slug, outcome, _ in outcomes if outcome == "pending_review"} == PENDING
    assert sum(outcome == "loaded (validated)" for _, outcome, _ in outcomes) == 9
    assert sum(outcome == "loaded (reviewed)" for _, outcome, _ in outcomes) == 5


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
    assert load_and_snapshot() == first and len(first["hist_event"]) == 14


def test_open_review_items_load_only_after_a_decision(tmp_path):
    decisions = json.loads((ROOT / DECISIONS_FILE).read_text())
    decisions["decisions"] += [
        {"slug": p["slug"], "code": p["code"], "action": p["recommended_action"], "subjects": p.get("subjects", []),
         "decided_by": "test reviewer", "decided_on": "2026-12-18", "justification": p["reason"]}
        for p in decisions.pop("proposals")]
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps(decisions))
    with Session(sqlite_engine()) as session:
        outcomes = load_all(session, ROOT, decisions_file=path)
        assert all(outcome.startswith("loaded") for _, outcome, _ in outcomes)
        flagged = session.execute(select(HistTeamResult.school_name_reported, HistTeamResult.total_strokes)
                                  .where(HistTeamResult.review_status == "source_discrepancy")).all()
        assert flagged == [("Sacramento State", 866)]  # kept exactly as printed
        california = session.scalars(select(HistTeamResult.school_team_id)
                                     .where(HistTeamResult.school_name_reported == "California")).all()
        assert len(california) >= 2 and set(california) == {None}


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
