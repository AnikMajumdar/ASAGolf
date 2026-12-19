"""Database queries that build analytics records. All database access for analytics lives here.

Only hole-level rounds are loaded: a round is read through its `hole_score` rows, so a round without hole
scores (for example a future round-total-only record) can never enter hole-level analytics. A round is only
loaded when its player is on the UC Davis roster for that tournament's season.

The historical round totals (2021-22, 2022-23) are read only by the `historical_*` and `*_round_total*`
functions at the end, from the separate `hist_*` tables. Results whose identity is held
(`hist_unresolved_*`) are read only for an event's own listing, never as player data.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, distinct, func, select, true
from sqlalchemy.orm import Session

from .analytics.records import HoleResult, PlayerRoundRecord, TeamResultRecord, TeamRoundRecord
from .analytics.round_totals import RoundTotalRecord
from .models import (
    Course,
    HistEvent,
    HistPlayerResult,
    HistPlayerRound,
    HistTeamResult,
    HistTeamRound,
    HistUnresolvedPlayerResult,
    HistUnresolvedPlayerRound,
    HolePar,
    HoleScore,
    Player,
    RosterMembership,
    RoundScore,
    SchoolTeam,
    Season,
    SourceDocument,
    TeamResult,
    TeamRoundResult,
    Tournament,
    TournamentRound,
)


def load_player_rounds(
    session: Session,
    *,
    seasons: Sequence[str] | None = None,
    tournament_ids: Sequence[str] | None = None,
    player_ids: Sequence[int] | None = None,
) -> list[PlayerRoundRecord]:
    """UC Davis player rounds with their hole scores, pars and yardages."""
    stmt = (
        select(
            RoundScore.id, Player.id, Player.full_name, Season.label, Tournament.clippd_tournament_id, Tournament.name,
            Tournament.start_date, RoundScore.round_number, Course.clippd_course_id, Course.name, RoundScore.entry_type,
            RoundScore.team_label, RoundScore.starting_hole, HoleScore.hole_number, HolePar.par, HoleScore.strokes,
            HolePar.yards,
        )
        .join(Player, Player.id == RoundScore.player_id)
        .join(Tournament, Tournament.id == RoundScore.tournament_id)
        .join(Season, Season.id == Tournament.season_id)
        .join(RosterMembership, and_(RosterMembership.player_id == Player.id, RosterMembership.season_id == Season.id))
        .join(TournamentRound, and_(TournamentRound.tournament_id == RoundScore.tournament_id,
                                    TournamentRound.round_number == RoundScore.round_number))
        .join(Course, Course.id == TournamentRound.course_id)
        .join(HoleScore, HoleScore.round_score_id == RoundScore.id)
        .join(HolePar, and_(HolePar.tournament_id == RoundScore.tournament_id, HolePar.round_number == RoundScore.round_number,
                            HolePar.hole_number == HoleScore.hole_number))
        .where(TournamentRound.status == "ACTIVE")
        .order_by(Tournament.start_date, Tournament.clippd_tournament_id, RoundScore.round_number, Player.full_name,
                  HoleScore.hole_number)
    )
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if tournament_ids is not None:
        stmt = stmt.where(Tournament.clippd_tournament_id.in_(tournament_ids))
    if player_ids is not None:
        stmt = stmt.where(Player.id.in_(player_ids))

    rounds: dict[int, dict] = {}
    holes: dict[int, list[HoleResult]] = defaultdict(list)
    for (score_id, player_id, player_name, season, tournament_id, tournament_name, start, round_number, course_id,
         course_name, entry_type, team_label, starting_hole, hole_number, par, strokes, yards) in session.execute(stmt):
        rounds.setdefault(score_id, dict(
            player_id=player_id, player_name=player_name, season=season, tournament_id=tournament_id,
            tournament_name=tournament_name, tournament_start=start, round_number=round_number, course_id=course_id,
            course_name=course_name, entry_type=entry_type, team_label=team_label, starting_hole=starting_hole,
        ))
        holes[score_id].append(HoleResult(hole_number=hole_number, par=par, strokes=strokes, yards=yards))
    return [PlayerRoundRecord(**fields, holes=tuple(holes[score_id])) for score_id, fields in rounds.items()]


def load_team_results(
    session: Session,
    *,
    seasons: Sequence[str] | None = None,
    tournament_ids: Sequence[str] | None = None,
) -> list[TeamResultRecord]:
    """Team results for every school in the selected tournaments (team level only)."""
    stmt = (
        select(TeamResult, SchoolTeam.clippd_school_id, Tournament.clippd_tournament_id, Tournament.name,
               Tournament.start_date, Tournament.team_counting_scores, Season.label)
        .join(SchoolTeam, SchoolTeam.id == TeamResult.school_team_id)
        .join(Tournament, Tournament.id == TeamResult.tournament_id)
        .join(Season, Season.id == Tournament.season_id)
        .order_by(Tournament.start_date, Tournament.clippd_tournament_id, TeamResult.position, SchoolTeam.clippd_school_id)
    )
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if tournament_ids is not None:
        stmt = stmt.where(Tournament.clippd_tournament_id.in_(tournament_ids))
    rows = session.execute(stmt).all()

    round_rows = session.scalars(
        select(TeamRoundResult).where(TeamRoundResult.team_result_id.in_([row[0].id for row in rows]))
    ).all() if rows else []
    team_rounds: dict[int, list[TeamRoundRecord]] = defaultdict(list)
    for r in round_rows:
        team_rounds[r.team_result_id].append(TeamRoundRecord(round_number=r.round_number, strokes=r.strokes, to_par=r.to_par))

    return [
        TeamResultRecord(
            tournament_id=tournament_id, tournament_name=tournament_name, season=season, tournament_start=start,
            counting_scores=counting, school_id=school_id, school_name=result.school_name_reported,
            team_label=result.team_label, position=result.position, is_tied=result.is_tied,
            rounds=tuple(sorted(team_rounds[result.id], key=lambda r: r.round_number)),
            total_strokes=result.total_strokes, total_to_par=result.total_to_par,
        )
        for result, school_id, tournament_id, tournament_name, start, counting, season in rows
    ]


def list_seasons(session: Session) -> list[str]:
    return list(session.scalars(select(Season.label).order_by(Season.start_year)))


# --- Catalog queries for the API ------------------------------------------------------------------------------

def data_version(session: Session) -> datetime | None:
    """When data was last ingested (latest source document). Responses only change when this changes."""
    return session.scalar(select(func.max(SourceDocument.ingested_at)))


def season_overview(session: Session) -> list[dict]:
    """Every season with counts of its hole-level data, its round-total (historical) data and roster players."""
    tournaments = dict(session.execute(select(Tournament.season_id, func.count(Tournament.id)).group_by(Tournament.season_id)).all())
    rounds = dict(session.execute(
        select(Tournament.season_id, func.count(RoundScore.id)).join(RoundScore, RoundScore.tournament_id == Tournament.id)
        .group_by(Tournament.season_id)).all())
    teams = dict(session.execute(
        select(Tournament.season_id, func.count(TeamResult.id)).join(TeamResult, TeamResult.tournament_id == Tournament.id)
        .group_by(Tournament.season_id)).all())
    roster = dict(session.execute(select(RosterMembership.season_id, func.count()).group_by(RosterMembership.season_id)).all())
    hist_events = dict(session.execute(select(HistEvent.season_id, func.count(HistEvent.id)).group_by(HistEvent.season_id)).all())
    hist_teams = dict(session.execute(
        select(HistEvent.season_id, func.count(HistTeamResult.id)).join(HistTeamResult, HistTeamResult.hist_event_id == HistEvent.id)
        .group_by(HistEvent.season_id)).all())
    hist_rounds = dict(session.execute(
        select(HistPlayerResult.season_id, func.count()).join(HistPlayerRound, HistPlayerRound.hist_player_result_id == HistPlayerResult.id)
        .where(HistPlayerRound.status == "recorded").group_by(HistPlayerResult.season_id)).all())
    overview = []
    for s in session.scalars(select(Season).order_by(Season.start_year)):
        hole_level, round_totals = tournaments.get(s.id, 0) > 0, hist_events.get(s.id, 0) > 0
        overview.append({
            "label": s.label, "start_year": s.start_year, "tournaments": tournaments.get(s.id, 0),
            "player_rounds": rounds.get(s.id, 0), "team_results": teams.get(s.id, 0), "roster_players": roster.get(s.id, 0),
            "historical_events": hist_events.get(s.id, 0), "historical_team_results": hist_teams.get(s.id, 0),
            "historical_player_rounds": hist_rounds.get(s.id, 0),
            "data_granularity": ("both" if hole_level and round_totals else "hole_level" if hole_level
                                 else "round_totals" if round_totals else "none"),
        })
    return overview


def list_tournaments(session: Session, *, seasons: Sequence[str] | None = None,
                     tournament_ids: Sequence[str] | None = None) -> list[dict]:
    """Tournaments with their round set-up and how much UC Davis and team data each has."""
    stmt = select(Tournament, Season.label).join(Season, Season.id == Tournament.season_id)
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if tournament_ids is not None:
        stmt = stmt.where(Tournament.clippd_tournament_id.in_(tournament_ids))
    rows = session.execute(stmt.order_by(Tournament.start_date, Tournament.clippd_tournament_id)).all()
    ids = [t.id for t, _ in rows]
    rounds: dict[int, list[dict]] = defaultdict(list)
    for tr, course in session.execute(
        select(TournamentRound, Course).join(Course, Course.id == TournamentRound.course_id)
        .where(TournamentRound.tournament_id.in_(ids)).order_by(TournamentRound.round_number)
    ):
        rounds[tr.tournament_id].append({"round_number": tr.round_number, "course_id": course.clippd_course_id,
                                         "course_name": course.name, "par": tr.total_par, "yards": tr.total_yards,
                                         "status": tr.status})
    player_rounds = dict(session.execute(select(RoundScore.tournament_id, func.count(RoundScore.id))
                                         .where(RoundScore.tournament_id.in_(ids)).group_by(RoundScore.tournament_id)).all())
    team_results = dict(session.execute(select(TeamResult.tournament_id, func.count(TeamResult.id))
                                        .where(TeamResult.tournament_id.in_(ids)).group_by(TeamResult.tournament_id)).all())
    return [
        {"tournament_id": t.clippd_tournament_id, "name": t.name, "season": label, "start_date": t.start_date,
         "end_date": t.end_date, "venue": t.venue, "is_complete": t.is_complete, "rounds": rounds.get(t.id, []),
         "uc_davis_player_rounds": player_rounds.get(t.id, 0), "team_results": team_results.get(t.id, 0)}
        for t, label in rows
    ]


def list_players(session: Session, *, seasons: Sequence[str] | None = None) -> list[dict]:
    """UC Davis players with their roster seasons and round counts (hole-level and round totals). Only roster members
    are listed."""
    memberships: dict[int, list[str]] = defaultdict(list)
    names: dict[int, str] = {}
    for player, label in session.execute(
        select(Player, Season.label).join(RosterMembership, RosterMembership.player_id == Player.id)
        .join(Season, Season.id == RosterMembership.season_id).order_by(Season.start_year)
    ):
        memberships[player.id].append(label)
        names[player.id] = player.full_name
    round_counts = dict(session.execute(
        select(RoundScore.player_id, func.count(RoundScore.id)).join(Tournament, Tournament.id == RoundScore.tournament_id)
        .join(Season, Season.id == Tournament.season_id)
        .where(Season.label.in_(seasons) if seasons is not None else true()).group_by(RoundScore.player_id)).all())
    historical = {pid: (events, rounds) for pid, events, rounds in session.execute(
        select(HistPlayerResult.player_id, func.count(distinct(HistPlayerResult.hist_event_id)), func.count())
        .join(HistPlayerRound, HistPlayerRound.hist_player_result_id == HistPlayerResult.id)
        .join(Season, Season.id == HistPlayerResult.season_id)
        .where(HistPlayerRound.status == "recorded", Season.label.in_(seasons) if seasons is not None else true())
        .group_by(HistPlayerResult.player_id))}
    return [
        {"player_id": pid, "name": names[pid], "roster_seasons": memberships[pid], "rounds": round_counts.get(pid, 0),
         "historical_events": historical.get(pid, (0, 0))[0], "historical_rounds": historical.get(pid, (0, 0))[1]}
        for pid in sorted(names, key=lambda p: names[p])
        if seasons is None or set(seasons) & set(memberships[pid])
    ]


def get_player(session: Session, player_id: int) -> dict | None:
    """A UC Davis player who is on at least one roster, or None."""
    return next((p for p in list_players(session) if p["player_id"] == player_id), None)


# --- Historical round totals (2021-22, 2022-23) -------------------------------------------------------------

def _finish_label(position: int | None, tied: bool | None) -> str | None:
    return None if position is None else f"{'T' if tied else ''}{position}"


def _rounds_by_parent(rows: Sequence) -> dict[int, list[dict]]:
    """(parent id, round number, strokes, status) rows as round lists per parent, in round order."""
    grouped: dict[int, list[dict]] = defaultdict(list)
    for parent, number, strokes, status in sorted(rows, key=lambda r: (r[0], r[1])):
        grouped[parent].append({"round_number": number, "strokes": strokes, "status": status})
    return grouped


def list_historical_events(session: Session, *, seasons: Sequence[str] | None = None,
                           event_ids: Sequence[str] | None = None) -> list[dict]:
    """Historical events with their provenance, review status, field size and UC Davis team finish."""
    stmt = (select(HistEvent, Season.label, SourceDocument.url)
            .join(Season, Season.id == HistEvent.season_id)
            .join(SourceDocument, SourceDocument.id == HistEvent.source_document_id))
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if event_ids is not None:
        stmt = stmt.where(HistEvent.slug.in_(event_ids))
    rows = session.execute(stmt.order_by(HistEvent.start_date, HistEvent.slug)).all()
    ids = [e.id for e, _, _ in rows]
    field = dict(session.execute(select(HistTeamResult.hist_event_id, func.count()).where(HistTeamResult.hist_event_id.in_(ids))
                                 .group_by(HistTeamResult.hist_event_id)).all())
    ucd = {t.hist_event_id: t for t in session.scalars(
        select(HistTeamResult).where(HistTeamResult.hist_event_id.in_(ids), HistTeamResult.is_uc_davis))}
    ucd_rounds = _rounds_by_parent(session.execute(
        select(HistTeamRound.hist_team_result_id, HistTeamRound.round_number, HistTeamRound.strokes, HistTeamRound.status)
        .where(HistTeamRound.hist_team_result_id.in_([t.id for t in ucd.values()]))).all())
    players = dict(session.execute(select(HistPlayerResult.hist_event_id, func.count())
                                   .where(HistPlayerResult.hist_event_id.in_(ids)).group_by(HistPlayerResult.hist_event_id)).all())
    held = dict(session.execute(select(HistUnresolvedPlayerResult.hist_event_id, func.count())
                                .where(HistUnresolvedPlayerResult.hist_event_id.in_(ids))
                                .group_by(HistUnresolvedPlayerResult.hist_event_id)).all())
    items = []
    for e, label, url in rows:
        team = ucd.get(e.id)
        items.append({
            "event_id": e.slug, "season": label, "name": e.name, "start_date": e.start_date, "end_date": e.end_date,
            "venue": e.venue_text, "course": e.course_text, "rounds": e.rounds, "par_per_round": e.par_per_round,
            "par_source": e.par_source, "review_status": e.review_status, "review_note": e.review_note,
            "source_url": url, "field_size": field.get(e.id, 0),
            "uc_davis_finish": _finish_label(team.position, team.is_tied) if team else None,
            "uc_davis_round_strokes": [r["strokes"] for r in ucd_rounds.get(team.id, [])] if team else [],
            "uc_davis_total_strokes": team.total_strokes if team else None,
            "uc_davis_total_to_par": team.total_to_par if team else None,
            "uc_davis_player_count": players.get(e.id, 0), "unresolved_entry_count": held.get(e.id, 0),
        })
    return items


def get_historical_event(session: Session, event_id: str) -> dict | None:
    """One historical event with every team row (team level only), UC Davis player results and held entries."""
    found = list_historical_events(session, event_ids=[event_id])
    if not found:
        return None
    event = found[0]
    hist_id = session.scalar(select(HistEvent.id).where(HistEvent.slug == event_id))

    teams = session.execute(
        select(HistTeamResult, SchoolTeam.clippd_school_id).outerjoin(SchoolTeam, SchoolTeam.id == HistTeamResult.school_team_id)
        .where(HistTeamResult.hist_event_id == hist_id).order_by(HistTeamResult.listing_order)).all()
    team_rounds = _rounds_by_parent(session.execute(
        select(HistTeamRound.hist_team_result_id, HistTeamRound.round_number, HistTeamRound.strokes, HistTeamRound.status)
        .where(HistTeamRound.hist_team_result_id.in_([t.id for t, _ in teams]))).all())
    event["teams"] = []
    for t, clippd_id in teams:
        rounds = team_rounds.get(t.id, [])
        recorded = [r["strokes"] for r in rounds if r["strokes"] is not None]
        rounds_sum = sum(recorded) if rounds and len(recorded) == len(rounds) else None
        event["teams"].append({
            "listing_order": t.listing_order, "school_name": t.school_name_reported, "is_uc_davis": t.is_uc_davis,
            "clippd_school_id": clippd_id, "position": t.position, "is_tied": t.is_tied,
            "finish_label": _finish_label(t.position, t.is_tied), "rounds": rounds, "total_strokes": t.total_strokes,
            "total_to_par": t.total_to_par, "rounds_sum": rounds_sum,
            "total_minus_rounds": t.total_strokes - rounds_sum if t.total_strokes is not None and rounds_sum is not None else None,
            "review_status": t.review_status, "review_note": t.review_note,
        })

    players = session.execute(
        select(HistPlayerResult, Player.full_name).join(Player, Player.id == HistPlayerResult.player_id)
        .where(HistPlayerResult.hist_event_id == hist_id)).all()
    player_rounds = _rounds_by_parent(session.execute(
        select(HistPlayerRound.hist_player_result_id, HistPlayerRound.round_number, HistPlayerRound.strokes, HistPlayerRound.status)
        .where(HistPlayerRound.hist_player_result_id.in_([p.id for p, _ in players]))).all())
    event["players"] = [
        {"player_id": p.player_id, "player_name": name, "name_as_printed": p.name_as_printed, "identity_basis": p.identity_basis,
         "entry_type": p.entry_type, "position_text": p.position_text, "position": p.position, "is_tied": p.is_tied,
         "rounds": player_rounds.get(p.id, []), "total_strokes": p.total_strokes, "total_to_par": p.total_to_par}
        for p, name in sorted(players, key=lambda row: (row[0].position is None, row[0].position or 0, row[1]))
    ]

    held = list(session.scalars(select(HistUnresolvedPlayerResult).where(HistUnresolvedPlayerResult.hist_event_id == hist_id)))
    held_rounds = _rounds_by_parent(session.execute(
        select(HistUnresolvedPlayerRound.hist_unresolved_player_result_id, HistUnresolvedPlayerRound.round_number,
               HistUnresolvedPlayerRound.strokes, HistUnresolvedPlayerRound.status)
        .where(HistUnresolvedPlayerRound.hist_unresolved_player_result_id.in_([h.id for h in held]))).all())
    event["unresolved_entries"] = [
        {"name_as_printed": h.name_as_printed, "identity_status": "held", "entry_type": h.entry_type,
         "position_text": h.position_text, "position": h.position, "is_tied": h.is_tied, "rounds": held_rounds.get(h.id, []),
         "total_strokes": h.total_strokes, "total_to_par": h.total_to_par, "hold_reason": h.hold_reason}
        for h in sorted(held, key=lambda h: (h.position is None, h.position or 0, h.name_as_printed))
    ]
    return event


def historical_player_results(session: Session, player_id: int, *, seasons: Sequence[str] | None = None) -> list[dict]:
    """A roster player's results in historical events (round totals), in date order."""
    stmt = (select(HistPlayerResult, HistEvent, Season.label)
            .join(HistEvent, HistEvent.id == HistPlayerResult.hist_event_id)
            .join(Season, Season.id == HistEvent.season_id)
            .where(HistPlayerResult.player_id == player_id))
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    rows = session.execute(stmt.order_by(HistEvent.start_date, HistEvent.slug)).all()
    rounds = _rounds_by_parent(session.execute(
        select(HistPlayerRound.hist_player_result_id, HistPlayerRound.round_number, HistPlayerRound.strokes, HistPlayerRound.status)
        .where(HistPlayerRound.hist_player_result_id.in_([r.id for r, _, _ in rows]))).all())
    return [
        {"event_id": e.slug, "event_name": e.name, "season": label, "start_date": e.start_date, "end_date": e.end_date,
         "name_as_printed": r.name_as_printed, "identity_basis": r.identity_basis, "entry_type": r.entry_type,
         "position_text": r.position_text, "position": r.position, "is_tied": r.is_tied, "rounds": rounds.get(r.id, []),
         "total_strokes": r.total_strokes, "total_to_par": r.total_to_par, "par_per_round": e.par_per_round,
         "par_source": e.par_source}
        for r, e, label in rows
    ]


def load_round_total_records(session: Session, *, seasons: Sequence[str] | None = None,
                             player_ids: Sequence[int] | None = None) -> list[RoundTotalRecord]:
    """Recorded historical round totals of roster players. Held identities are never read here."""
    stmt = (
        select(HistPlayerResult.player_id, Player.full_name, Season.label, HistEvent.slug, HistEvent.name,
               HistEvent.start_date, HistPlayerRound.round_number, HistPlayerRound.strokes, HistEvent.par_per_round)
        .join(HistPlayerResult, HistPlayerResult.id == HistPlayerRound.hist_player_result_id)
        .join(HistEvent, HistEvent.id == HistPlayerResult.hist_event_id)
        .join(Season, Season.id == HistEvent.season_id)
        .join(Player, Player.id == HistPlayerResult.player_id)
        .join(RosterMembership, and_(RosterMembership.player_id == HistPlayerResult.player_id,
                                     RosterMembership.season_id == HistEvent.season_id))
        .where(HistPlayerRound.status == "recorded")
        .order_by(HistEvent.start_date, HistEvent.slug, Player.full_name, HistPlayerRound.round_number)
    )
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if player_ids is not None:
        stmt = stmt.where(HistPlayerResult.player_id.in_(player_ids))
    return [
        RoundTotalRecord(player_id=pid, player_name=name, season=label, event_id=slug, event_name=event_name,
                         event_start=start, round_number=number, strokes=strokes, par=par)
        for pid, name, label, slug, event_name, start, number, strokes, par in session.execute(stmt)
        if strokes is not None  # a recorded round always has strokes (CHECK constraint); this narrows the type
    ]
