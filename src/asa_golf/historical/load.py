"""Load reviewed historical round-total records into the hist_* tables.

Run from the repository root (one transaction; --dry-run rolls it back):
    uv run --env-file .env python -m asa_golf.historical.load [--dry-run]

A record is loaded only when it is validated, or when every review reason it carries is resolved by a decision
in data/historical/review_decisions.json. The loader re-checks every record itself (row sums, the UC Davis team
score against its lineup, duplicates, identities) instead of trusting the parser's verdict. Loading is idempotent:
rows are matched on natural keys (event slug, team listing order, player, printed name) and updated in place.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from ..ingest import load_aliases, load_roster
from ..loads import LoadOutcome, run_load
from ..models import (
    HistEvent,
    HistPlayerResult,
    HistPlayerRound,
    HistTeamResult,
    HistTeamRound,
    HistUnresolvedPlayerResult,
    HistUnresolvedPlayerRound,
    Player,
    RosterMembership,
    SchoolTeam,
    Season,
    SourceDocument,
)
from ..schemas import RosterFile
from .pdf_records import OUTPUT_DIR, ROSTER_DIR, Identities

DECISIONS_FILE = Path("data/historical/review_decisions.json")
SOURCE = "ucdavis"
UC_DAVIS = "UC Davis"
COUNTING_SCORES = 4  # each team round counts the best four lineup scores
ENTRY_TYPES = {"team_lineup": "team", "individual": "individual", None: "unknown"}
ROUND_MARKS = {"WD": "withdrawn", "DQ": "disqualified"}  # any other printed mark is stored as missing


# --- The parts of a parsed record that the loader uses ----------------------------------------------------------

class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RecordedRow(_Model):
    position_text: str | None = None
    position: int | None = None
    rounds: list[int | None]
    round_marks: list[str | None] | None = None
    total: int | None = None
    to_par: str | None = None
    tie_marker_printed: bool | None = None


class TeamRow(_Model):
    school: str
    is_uc_davis: bool
    recorded: RecordedRow
    position: int | None = None
    tied: bool | None = None
    derived: dict


class PlayerRow(_Model):
    name_as_printed: str
    name: str
    canonical_name: str | None
    name_match: str
    recorded: RecordedRow
    derived: dict
    entry_type: Literal["team_lineup", "individual"] | None = None


class ReviewReason(_Model):
    code: str
    detail: str


class Record(_Model):
    season: str
    slug: str
    status: Literal["validated", "needs_review"]
    review_reasons: list[ReviewReason]
    event: dict
    provenance: dict
    teams: list[TeamRow] = Field(min_length=1)
    uc_davis_players: list[PlayerRow] = Field(min_length=1)
    validation: dict

    @property
    def rounds(self) -> int:
        return int(self.event["derived"]["rounds"])


class Decision(_Model):
    """A person's resolution of one review reason of one record."""

    slug: str
    code: str
    action: Literal["hold_unresolved", "keep_as_printed", "accept"]
    subjects: list[str] = []  # held player names (hold_unresolved) or school names (keep_as_printed)
    decided_by: str
    decided_on: date
    justification: str = Field(min_length=20)

    def describe(self) -> str:
        return f"{self.code}: {self.action} ({self.decided_by}, {self.decided_on}). {self.justification}"


class DecisionFile(_Model):
    description: str
    decisions: list[Decision]
    proposals: list[dict] = []  # recommendations awaiting a decision; never applied


# --- Checks and the load plan (pure: no database) ---------------------------------------------------------------

@dataclass
class Issue:
    code: str
    detail: str
    subject: str | None = None  # school or player name


@dataclass
class PlayerPlan:
    row: PlayerRow
    canonical_name: str | None  # None: identity held
    hold_reason: str | None = None


@dataclass
class EventPlan:
    record: Record
    record_path: Path
    record_sha256: str
    decisions: list[Decision]
    players: list[PlayerPlan]
    discrepant_schools: dict[str, str] = field(default_factory=dict)  # school -> note
    unlinked_schools: set[str] = field(default_factory=set)  # printed names never linked to a Clippd team

    @property
    def review_status(self) -> str:
        return "reviewed" if self.decisions else "validated"

    @property
    def review_note(self) -> str | None:
        return " | ".join(d.describe() for d in self.decisions) or None


@dataclass
class Pending:
    slug: str
    reasons: list[str]


def check_record(record: Record) -> list[Issue]:
    """Independent checks: rounds per row, row sums, duplicates, the UC Davis team and its lineup score."""
    issues: list[Issue] = []
    n = record.rounds
    rows: list[tuple[str, str, RecordedRow]] = [("team", t.school, t.recorded) for t in record.teams]
    rows += [("player", p.name, p.recorded) for p in record.uc_davis_players]
    for kind, subject, rec in rows:
        if len(rec.rounds) != n:
            issues.append(Issue("round_count", f"{kind} {subject}: {len(rec.rounds)} rounds, expected {n}", subject))
        elif rec.total is not None and None not in rec.rounds and sum(r or 0 for r in rec.rounds) != rec.total:
            issues.append(Issue("rounds_sum_mismatch", f"{kind} {subject}: rounds add to "
                                f"{sum(r or 0 for r in rec.rounds)}, printed total {rec.total}", subject))

    schools = Counter(t.school for t in record.teams)
    for school, count in schools.items():
        if count > 1:
            issues.append(Issue("duplicate_team_name", f"{count} team rows are printed as {school!r}", school))
    names = Counter(p.name for p in record.uc_davis_players)
    for name, count in names.items():
        if count > 1:
            issues.append(Issue("duplicate_player", f"{name!r} is listed {count} times", name))

    ucd = [t for t in record.teams if t.is_uc_davis]
    if len(ucd) != 1:
        issues.append(Issue("uc_davis_team", f"{len(ucd)} UC Davis team rows (expected 1)"))
    else:
        issues += check_team_score(record, ucd[0])
    return issues


def check_team_score(record: Record, team: TeamRow) -> list[Issue]:
    """Each UC Davis team round must equal the sum of the best four lineup scores (all of them when four played)."""
    lineup = [p for p in record.uc_davis_players if p.entry_type == "team_lineup"]
    if len(lineup) < COUNTING_SCORES:
        return [Issue("best4_cannot_verify", f"{len(lineup)} lineup players; a team score needs {COUNTING_SCORES}")]
    issues = []
    for i, team_strokes in enumerate(team.recorded.rounds):
        scores = sorted(s for p in lineup if (s := p.recorded.rounds[i]) is not None)
        if team_strokes is None or len(scores) < COUNTING_SCORES:
            issues.append(Issue("best4_cannot_verify", f"round {i + 1}: team or lineup scores missing"))
        elif sum(scores[:COUNTING_SCORES]) != team_strokes:
            issues.append(Issue("best4_mismatch", f"round {i + 1}: team {team_strokes}, best four of the lineup "
                                f"{sum(scores[:COUNTING_SCORES])}"))
    return issues


def plan_event(record: Record, record_path: Path, record_sha256: str, identities: Identities,
               decisions: Sequence[Decision]) -> EventPlan | Pending:
    """Decide how a record is loaded, or why it waits for review. Nothing is accepted without a decision."""
    mine = [d for d in decisions if d.slug == record.slug]
    by_code: dict[str, list[Decision]] = {}
    for d in mine:
        by_code.setdefault(d.code, []).append(d)

    if record.status == "validated" and record.review_reasons:
        return Pending(record.slug, ["record is marked validated but lists review reasons"])
    codes = {r.code for r in record.review_reasons}
    unresolved_codes = sorted(c for c in codes if c not in by_code)

    players, held = [], by_code.get("uc_davis_name_not_on_roster", [])
    held_names = {name: d for d in held if d.action == "hold_unresolved" for name in d.subjects}
    problems = [f"{c}: no review decision" for c in unresolved_codes]
    printed = {p.name for p in record.uc_davis_players}
    problems += [f"a decision holds {name!r}, who is not in this record" for name in held_names if name not in printed]
    for p in record.uc_davis_players:
        canonical, _ = identities.canonical_name(p.name, record.season)
        if canonical != p.canonical_name:
            problems.append(f"{p.name}: record says {p.canonical_name!r}, the rosters and registry say {canonical!r} "
                            "(regenerate the records)")
        if canonical is None:
            decision = held_names.get(p.name)
            if decision is None:
                problems.append(f"{p.name}: not on the {record.season} roster and not held by a decision")
                continue
            players.append(PlayerPlan(p, None, decision.describe()))
        else:
            players.append(PlayerPlan(p, canonical))

    discrepant: dict[str, str] = {}
    unlinked: set[str] = set()
    for issue in check_record(record):
        if issue.code == "rounds_sum_mismatch":
            keep = next((d for d in by_code.get(issue.code, []) if d.action == "keep_as_printed"
                         and issue.subject in d.subjects), None)
            is_team = any(t.school == issue.subject and not t.is_uc_davis for t in record.teams)
            if keep is None or not is_team:
                problems.append(f"{issue.detail} (only another school's printed total may be kept, by decision)")
            else:
                discrepant[issue.subject or ""] = keep.describe()
        elif issue.code == "duplicate_team_name":
            # The decision must name the school; repeated names are kept as separate rows and never linked to Clippd.
            if not any(d.action == "accept" and issue.subject in d.subjects for d in by_code.get(issue.code, [])):
                problems.append(f"{issue.detail} (needs an accept decision naming {issue.subject!r})")
            else:
                unlinked.add(issue.subject or "")
        elif issue.code == "best4_cannot_verify":
            if not any(d.action == "accept" for d in by_code.get(issue.code, [])):
                problems.append(f"{issue.detail} (needs an accept decision)")
        else:
            problems.append(issue.detail)
    if problems:
        return Pending(record.slug, problems)
    return EventPlan(record, record_path, record_sha256, mine, players, discrepant, unlinked)


def read_records(root: Path, records_dir: Path | None = None) -> list[tuple[Path, Record, str]]:
    """Every record file with its parsed content and SHA-256, in file order. Paths are relative to the root."""
    base = root / (records_dir or OUTPUT_DIR)
    found = []
    for path in sorted(base.glob("*/*.json")):
        raw = path.read_bytes()
        found.append((path.relative_to(root), Record.model_validate_json(raw), hashlib.sha256(raw).hexdigest()))
    return found


def check_duplicates(records: Sequence[tuple[Path, Record, str]]) -> list[str]:
    """Two records must not share a PDF, an event or a slug."""
    problems = []
    for label, key in (("PDF", lambda r: r.provenance["sha256"]), ("slug", lambda r: r.slug),
                       ("event", lambda r: (r.season, r.event["schedule"]["event_name"],
                                            r.event["schedule"]["start_date"]))):
        counts = Counter(key(r) for _, r, _ in records)
        problems += [f"{label} {value} appears in {count} records" for value, count in counts.items() if count > 1]
    return problems


# --- Writing to the database ----------------------------------------------------------------------------------

def _season(session: Session, label: str) -> Season:
    season = session.scalar(select(Season).where(Season.label == label))
    if season is None:
        season = Season(label=label, start_year=int(label[:4]))
        session.add(season)
        session.flush()
    return season


def _source_document(session: Session, record: Record) -> SourceDocument:
    prov = record.provenance
    document = session.scalar(select(SourceDocument).where(SourceDocument.sha256 == prov["sha256"]))
    if document is None:
        fetched = prov.get("fetched_at_utc")
        document = SourceDocument(source=SOURCE, url=prov["site_pdf_url"], raw_path=prov["local_pdf"],
                                  sha256=prov["sha256"], retrieved_at=datetime.fromisoformat(fetched) if fetched else None)
        session.add(document)
        session.flush()
    return document


def _roster_player(session: Session, name: str, season: Season, roster: RosterFile) -> Player:
    player = session.scalar(select(Player).where(Player.full_name == name))
    if player is None:
        player = Player(full_name=name)
        session.add(player)
        session.flush()
    if session.get(RosterMembership, (player.id, season.id)) is None:
        session.add(RosterMembership(player_id=player.id, season_id=season.id, source_url=roster.source_url))
        session.flush()
    return player


def _round_status(strokes: int | None, mark: str | None) -> str:
    return "recorded" if strokes is not None else ROUND_MARKS.get((mark or "").upper(), "missing")


def _to_par(row: TeamRow | PlayerRow) -> int | None:
    value = row.derived.get("to_par_value")
    return int(value) if value is not None else None


def _school_links(session: Session, record: Record) -> dict[str, int]:
    """Clippd school teams whose name matches a printed name exactly, when both sides are unambiguous."""
    printed = Counter(t.school for t in record.teams)
    links = {}
    for school, count in printed.items():
        matches = list(session.scalars(select(SchoolTeam.id).where(SchoolTeam.name == school)))
        if count == 1 and len(matches) == 1:
            links[school] = matches[0]
    return links


def load_event(session: Session, plan: EventPlan, rosters: dict[str, RosterFile]) -> dict[str, int]:
    record = plan.record
    season = _season(session, record.season)
    source = _source_document(session, record)
    schedule = record.event["schedule"]
    par = record.validation["par"]
    par_value = par["derived_per_player_round"]["value"]
    par_label = par["par_label"]

    event = session.scalar(select(HistEvent).where(HistEvent.slug == record.slug))
    if event is None:
        event = HistEvent(slug=record.slug)
        session.add(event)
    event.season_id = season.id
    event.name = schedule["event_name"]
    event.start_date = date.fromisoformat(schedule["start_date"])
    event.end_date = date.fromisoformat(schedule["end_date"])
    event.venue_text = schedule.get("location")
    event.course_text = record.event["pdf_header"].get("course")
    event.rounds = record.rounds
    event.par_per_round = int(par_value) if par_value is not None and float(par_value).is_integer() else None
    event.par_source = None if event.par_per_round is None else ("printed" if par_label.startswith("OFFICIAL") else "derived")
    event.schedule_game_ids = ",".join(record.provenance.get("schedule_game_ids") or [])
    event.source_document_id = source.id
    event.record_path = plan.record_path.as_posix()
    event.record_sha256 = plan.record_sha256
    event.review_status = plan.review_status
    event.review_note = plan.review_note
    session.flush()

    counts = {"teams": 0, "team_rounds": 0, "players": 0, "player_rounds": 0, "held_players": 0}

    links = _school_links(session, record)
    teams = {t.listing_order: t for t in session.scalars(select(HistTeamResult).where(HistTeamResult.hist_event_id == event.id))}
    if teams:
        session.execute(delete(HistTeamRound).where(HistTeamRound.hist_team_result_id.in_([t.id for t in teams.values()])))
    for order, row in enumerate(record.teams, start=1):
        team = teams.pop(order, None) or HistTeamResult(hist_event_id=event.id, listing_order=order)
        session.add(team)
        team.school_name_reported = row.school
        team.is_uc_davis = row.is_uc_davis
        team.school_team_id = None if row.school in plan.unlinked_schools else links.get(row.school)
        team.position = row.position
        team.is_tied = bool(row.tied)
        team.total_strokes = row.recorded.total
        team.total_to_par = _to_par(row)
        note = plan.discrepant_schools.get(row.school)
        team.review_status = "source_discrepancy" if note else "validated"
        team.review_note = note
        session.flush()
        session.add_all(HistTeamRound(hist_team_result_id=team.id, round_number=i, strokes=s,
                                      status="recorded" if s is not None else "missing")
                        for i, s in enumerate(row.recorded.rounds, start=1))
        counts["teams"] += 1
        counts["team_rounds"] += len(row.recorded.rounds)
    for stale in teams.values():
        session.delete(stale)

    resolved = {p.player_id: p for p in session.scalars(select(HistPlayerResult).where(HistPlayerResult.hist_event_id == event.id))}
    held = {p.name_as_printed: p for p in session.scalars(
        select(HistUnresolvedPlayerResult).where(HistUnresolvedPlayerResult.hist_event_id == event.id))}
    if resolved:
        session.execute(delete(HistPlayerRound).where(HistPlayerRound.hist_player_result_id.in_([p.id for p in resolved.values()])))
    if held:
        session.execute(delete(HistUnresolvedPlayerRound).where(
            HistUnresolvedPlayerRound.hist_unresolved_player_result_id.in_([p.id for p in held.values()])))
    session.flush()

    for plan_row in plan.players:
        player_row = plan_row.row
        rec = player_row.recorded
        values = dict(entry_type=ENTRY_TYPES[player_row.entry_type], position_text=rec.position_text, position=rec.position,
                      is_tied=rec.tie_marker_printed, total_strokes=rec.total, total_to_par=_to_par(player_row))
        marks = rec.round_marks or [None] * len(rec.rounds)
        rounds = [(i, s, _round_status(s, m)) for i, (s, m) in enumerate(zip(rec.rounds, marks, strict=True), start=1)]
        if plan_row.canonical_name is None:
            result = held.pop(player_row.name_as_printed, None) or HistUnresolvedPlayerResult(
                hist_event_id=event.id, name_as_printed=player_row.name_as_printed)
            session.add(result)
            for key, value in values.items():
                setattr(result, key, value)
            result.hold_reason = plan_row.hold_reason or ""
            session.flush()
            session.add_all(HistUnresolvedPlayerRound(hist_unresolved_player_result_id=result.id, round_number=i,
                                                      strokes=s, status=status) for i, s, status in rounds)
            counts["held_players"] += 1
        else:
            player = _roster_player(session, plan_row.canonical_name, season, rosters[record.season])
            presult = resolved.pop(player.id, None) or HistPlayerResult(hist_event_id=event.id, player_id=player.id)
            session.add(presult)
            presult.season_id = season.id
            presult.name_as_printed = player_row.name_as_printed
            presult.identity_basis = "roster_name" if player_row.name == plan_row.canonical_name else "alias"
            for key, value in values.items():
                setattr(presult, key, value)
            presult.review_status = "validated"
            presult.review_note = None
            session.flush()
            session.add_all(HistPlayerRound(hist_player_result_id=presult.id, round_number=i, strokes=s, status=status)
                            for i, s, status in rounds)
            counts["players"] += 1
        counts["player_rounds"] += len(rounds)
    for stale_player in [*resolved.values(), *held.values()]:
        session.delete(stale_player)
    session.flush()
    return counts


def load_all(session: Session, root: Path, decisions_file: Path | None = None,
             records_dir: Path | None = None) -> list[tuple[str, str, dict[str, int] | list[str]]]:
    """Plan and load every record. Returns (slug, outcome, counts or reasons) per record, in file order."""
    records = read_records(root, records_dir)
    duplicates = check_duplicates(records)
    if duplicates:
        raise ValueError("duplicate records: " + "; ".join(duplicates))
    decision_file = DecisionFile.model_validate_json((root / (decisions_file or DECISIONS_FILE)).read_bytes())
    known = {r.slug for _, r, _ in records}
    unknown = sorted({d.slug for d in decision_file.decisions} - known)
    if unknown:
        raise ValueError(f"decisions refer to unknown records: {unknown}")
    seasons = sorted({r.season for _, r, _ in records})
    identities = Identities.load(root, seasons)
    registry = load_aliases(root / ROSTER_DIR / "aliases.json")
    rosters = {s: load_roster(root / ROSTER_DIR / f"ucdavis_womens_golf_{s}.json", registry) for s in seasons}

    outcomes: list[tuple[str, str, dict[str, int] | list[str]]] = []
    for path, record, digest in records:
        plan = plan_event(record, path, digest, identities, decision_file.decisions)
        if isinstance(plan, Pending):
            outcomes.append((record.slug, "pending_review", plan.reasons))
        else:
            outcomes.append((record.slug, f"loaded ({plan.review_status})", load_event(session, plan, rosters)))
    return outcomes


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load reviewed historical round-total records into the hist_* tables.")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: current directory)")
    parser.add_argument("--dry-run", action="store_true", help="check and load inside a transaction, then roll back")
    args = parser.parse_args(list(argv) if argv is not None else None)

    def work(session: Session) -> LoadOutcome:
        outcomes = load_all(session, args.root)
        for slug, outcome, detail in outcomes:
            print(f"{slug:<55} {outcome:<20} {json.dumps(detail)}")
        loaded = sum(o.startswith("loaded") for _, o, _ in outcomes)
        print(f"{loaded} of {len(outcomes)} records loaded; {len(outcomes) - loaded} pending review"
              + (" (dry run: rolled back)" if args.dry_run else ""))
        return LoadOutcome(sources_total=len(outcomes), sources_loaded=loaded,
                           detail=[{"source": slug, "outcome": outcome} for slug, outcome, _ in outcomes])

    result = run_load(create_engine(os.environ["DATABASE_URL"]), "historical", work, dry_run=args.dry_run)
    if not args.dry_run:
        print(f"load {result.load_id}: {result.status}; data {'changed' if result.changed else 'unchanged'}")


if __name__ == "__main__":
    main()
