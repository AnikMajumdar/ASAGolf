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
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, distinct, func, inspect, select, text, true
from sqlalchemy.orm import Session, aliased

from .analytics.records import UC_DAVIS_SCHOOL_ID, HoleResult, PlayerRoundRecord, TeamResultRecord, TeamRoundRecord
from .analytics.round_totals import RoundTotalRecord
from .models import (
    Course,
    DataLoad,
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
    """Team results for every school in the selected tournaments (team level only), with their rounds, in one query."""
    stmt = (
        select(TeamResult, SchoolTeam.clippd_school_id, Tournament.clippd_tournament_id, Tournament.name,
               Tournament.start_date, Tournament.team_counting_scores, Season.label,
               TeamRoundResult.round_number, TeamRoundResult.strokes, TeamRoundResult.to_par)
        .join(SchoolTeam, SchoolTeam.id == TeamResult.school_team_id)
        .join(Tournament, Tournament.id == TeamResult.tournament_id)
        .join(Season, Season.id == Tournament.season_id)
        .outerjoin(TeamRoundResult, TeamRoundResult.team_result_id == TeamResult.id)
        .order_by(Tournament.start_date, Tournament.clippd_tournament_id, TeamResult.position, SchoolTeam.clippd_school_id,
                  TeamResult.id, TeamRoundResult.round_number)
    )
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if tournament_ids is not None:
        stmt = stmt.where(Tournament.clippd_tournament_id.in_(tournament_ids))

    entries: dict[int, tuple] = {}
    team_rounds: dict[int, list[TeamRoundRecord]] = defaultdict(list)
    for result, school_id, tournament_id, tournament_name, start, counting, season, number, strokes, to_par in session.execute(stmt):
        entries.setdefault(result.id, (result, school_id, tournament_id, tournament_name, start, counting, season))
        if number is not None:
            team_rounds[result.id].append(TeamRoundRecord(round_number=number, strokes=strokes, to_par=to_par))
    return [
        TeamResultRecord(
            tournament_id=tournament_id, tournament_name=tournament_name, season=season, tournament_start=start,
            counting_scores=counting, school_id=school_id, school_name=result.school_name_reported,
            team_label=result.team_label, position=result.position, is_tied=result.is_tied,
            rounds=tuple(team_rounds[result.id]), total_strokes=result.total_strokes, total_to_par=result.total_to_par,
        )
        for result, school_id, tournament_id, tournament_name, start, counting, season in entries.values()
    ]


def list_seasons(session: Session) -> list[str]:
    return list(session.scalars(select(Season.label).order_by(Season.start_year)))


# --- Catalog queries for the API ------------------------------------------------------------------------------

SUCCESSFUL_LOADS = ("succeeded", "partial")


def _utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive UTC datetimes; PostgreSQL returns aware ones."""
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _version_inputs(session: Session) -> tuple[bool, datetime | None]:
    """Whether this connection may read the load history, and when a source document was last ingested."""
    if session.get_bind().dialect.name == "postgresql":
        # One round trip. to_regclass is NULL until the migration has run; the role may also lack the grant.
        readable, ingested = session.execute(text(
            "SELECT coalesce(has_table_privilege(to_regclass('public.data_load'), 'SELECT'), false), "
            "(SELECT max(ingested_at) FROM source_document)")).one()
        return bool(readable), _utc(ingested)
    readable = inspect(session.connection()).has_table(DataLoad.__tablename__)
    return readable, _utc(session.scalar(select(func.max(SourceDocument.ingested_at))))


def _last_change(session: Session) -> DataLoad | None:
    return session.scalar(select(DataLoad).where(DataLoad.status.in_(SUCCESSFUL_LOADS), DataLoad.changed)
                          .order_by(DataLoad.id.desc()).limit(1))


def data_version(session: Session) -> datetime | None:
    """When the data last changed: the latest recorded load that changed it, or, for data loaded before load history
    existed (or when this role cannot read it), the latest source document ingestion. Identical reloads never move it."""
    readable, ingested = _version_inputs(session)
    changed_at = _utc(session.scalar(select(func.max(DataLoad.finished_at)).where(
        DataLoad.status.in_(SUCCESSFUL_LOADS), DataLoad.changed))) if readable else None
    known = [v for v in (changed_at, ingested) if v is not None]
    return max(known) if known else None


def _load_item(load: DataLoad | None) -> dict | None:
    if load is None:
        return None
    return {"load_id": load.id, "loader": load.loader, "status": load.status, "started_at": _utc(load.started_at),
            "finished_at": _utc(load.finished_at), "changed": load.changed, "sources_total": load.sources_total,
            "sources_loaded": load.sources_loaded}


def dataset_status(session: Session, *, recent: int = 10) -> dict[str, Any]:
    """The dataset version, what it is based on, and the latest loads (no error text or source details)."""
    readable, ingested = _version_inputs(session)
    loads: list[DataLoad] = []
    last_change = last_success = None
    if readable:
        loads = list(session.scalars(select(DataLoad).order_by(DataLoad.id.desc()).limit(recent)))
        last_change = _last_change(session)
        last_success = session.scalar(select(DataLoad).where(DataLoad.status.in_(SUCCESSFUL_LOADS))
                                      .order_by(DataLoad.id.desc()).limit(1))
    changed_at = _utc(last_change.finished_at) if last_change else None
    known = [v for v in (changed_at, ingested) if v is not None]
    basis = ("load_history" if changed_at is not None and (ingested is None or changed_at >= ingested)
             else "source_documents" if ingested is not None else "none")
    return {
        "data_version": max(known) if known else None, "version_basis": basis, "load_history_available": readable,
        "dataset_fingerprint": last_success.dataset_fingerprint if last_success else None,
        "last_change": _load_item(last_change), "last_successful_load": _load_item(last_success),
        "recent_loads": [_load_item(load) for load in loads],
    }


def season_overview(session: Session) -> list[dict]:
    """Every season with counts of its hole-level data, its round-total (historical) data and roster players, in one
    query."""
    def count(stmt: Any) -> Any:
        return stmt.correlate(Season).scalar_subquery()

    columns = [
        count(select(func.count(Tournament.id)).where(Tournament.season_id == Season.id)),
        count(select(func.count(RoundScore.id)).join(Tournament, Tournament.id == RoundScore.tournament_id)
              .where(Tournament.season_id == Season.id)),
        count(select(func.count(TeamResult.id)).join(Tournament, Tournament.id == TeamResult.tournament_id)
              .where(Tournament.season_id == Season.id)),
        count(select(func.count()).select_from(RosterMembership).where(RosterMembership.season_id == Season.id)),
        count(select(func.count(HistEvent.id)).where(HistEvent.season_id == Season.id)),
        count(select(func.count(HistTeamResult.id)).join(HistEvent, HistEvent.id == HistTeamResult.hist_event_id)
              .where(HistEvent.season_id == Season.id)),
        count(select(func.count()).select_from(HistPlayerRound)
              .join(HistPlayerResult, HistPlayerResult.id == HistPlayerRound.hist_player_result_id)
              .where(HistPlayerResult.season_id == Season.id, HistPlayerRound.status == "recorded")),
    ]
    overview = []
    for label, start_year, tournaments, rounds, teams, roster, hist_events, hist_teams, hist_rounds in session.execute(
            select(Season.label, Season.start_year, *columns).order_by(Season.start_year)):
        hole_level, round_totals = tournaments > 0, hist_events > 0
        overview.append({
            "label": label, "start_year": start_year, "tournaments": tournaments, "player_rounds": rounds,
            "team_results": teams, "roster_players": roster, "historical_events": hist_events,
            "historical_team_results": hist_teams, "historical_player_rounds": hist_rounds,
            "data_granularity": ("both" if hole_level and round_totals else "hole_level" if hole_level
                                 else "round_totals" if round_totals else "none"),
        })
    return overview


def list_tournaments(session: Session, *, seasons: Sequence[str] | None = None,
                     tournament_ids: Sequence[str] | None = None) -> list[dict]:
    """Tournaments with their round set-up and how much UC Davis and team data each has (two queries)."""
    player_rounds = (select(func.count(RoundScore.id)).where(RoundScore.tournament_id == Tournament.id)
                     .correlate(Tournament).scalar_subquery())
    team_results = (select(func.count(TeamResult.id)).where(TeamResult.tournament_id == Tournament.id)
                    .correlate(Tournament).scalar_subquery())
    stmt = select(Tournament, Season.label, player_rounds, team_results).join(Season, Season.id == Tournament.season_id)
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if tournament_ids is not None:
        stmt = stmt.where(Tournament.clippd_tournament_id.in_(tournament_ids))
    rows = session.execute(stmt.order_by(Tournament.start_date, Tournament.clippd_tournament_id)).all()
    rounds: dict[int, list[dict]] = defaultdict(list)
    if rows:
        for tr, course in session.execute(
            select(TournamentRound, Course).join(Course, Course.id == TournamentRound.course_id)
            .where(TournamentRound.tournament_id.in_([t.id for t, *_ in rows])).order_by(TournamentRound.round_number)
        ):
            rounds[tr.tournament_id].append({"round_number": tr.round_number, "course_id": course.clippd_course_id,
                                             "course_name": course.name, "par": tr.total_par, "yards": tr.total_yards,
                                             "status": tr.status})
    return [
        {"tournament_id": t.clippd_tournament_id, "name": t.name, "season": label, "start_date": t.start_date,
         "end_date": t.end_date, "venue": t.venue, "is_complete": t.is_complete, "rounds": rounds.get(t.id, []),
         "uc_davis_player_rounds": n_rounds, "team_results": n_teams}
        for t, label, n_rounds, n_teams in rows
    ]


def list_players(session: Session, *, seasons: Sequence[str] | None = None) -> list[dict]:
    """UC Davis players with their roster seasons and round counts (hole-level and round totals), in one query. Only
    roster members are listed."""
    round_season, hist_season = aliased(Season), aliased(Season)

    def in_seasons(season: Any) -> Any:
        return season.label.in_(seasons) if seasons is not None else true()

    rounds = (select(func.count(RoundScore.id)).join(Tournament, Tournament.id == RoundScore.tournament_id)
              .join(round_season, round_season.id == Tournament.season_id)
              .where(RoundScore.player_id == Player.id, in_seasons(round_season)).correlate(Player).scalar_subquery())
    def recorded(*columns: Any) -> Any:
        return (select(*columns).select_from(HistPlayerResult)
                .join(HistPlayerRound, HistPlayerRound.hist_player_result_id == HistPlayerResult.id)
                .join(hist_season, hist_season.id == HistPlayerResult.season_id)
                .where(HistPlayerResult.player_id == Player.id, HistPlayerRound.status == "recorded", in_seasons(hist_season))
                .correlate(Player).scalar_subquery())

    hist_events = recorded(func.count(distinct(HistPlayerResult.hist_event_id)))
    hist_rounds = recorded(func.count())

    players: dict[int, dict] = {}
    for player_id, name, label, n_rounds, n_events, n_hist_rounds in session.execute(
        select(Player.id, Player.full_name, Season.label, rounds, hist_events, hist_rounds)
        .join(RosterMembership, RosterMembership.player_id == Player.id)
        .join(Season, Season.id == RosterMembership.season_id).order_by(Season.start_year)
    ):
        entry = players.setdefault(player_id, {"player_id": player_id, "name": name, "roster_seasons": [],
                                               "rounds": n_rounds, "historical_events": n_events,
                                               "historical_rounds": n_hist_rounds})
        entry["roster_seasons"].append(label)
    return [p for p in sorted(players.values(), key=lambda p: p["name"])
            if seasons is None or set(seasons) & set(p["roster_seasons"])]


def get_player(session: Session, player_id: int) -> dict | None:
    """A UC Davis player who is on at least one roster (name and roster seasons), or None. One query."""
    rows = session.execute(
        select(Player.full_name, Season.label).join(RosterMembership, RosterMembership.player_id == Player.id)
        .join(Season, Season.id == RosterMembership.season_id).where(Player.id == player_id).order_by(Season.start_year)
    ).all()
    if not rows:
        return None
    return {"player_id": player_id, "name": rows[0][0], "roster_seasons": [label for _, label in rows]}


# --- Historical round totals (2021-22, 2022-23) -------------------------------------------------------------

def _finish_label(position: int | None, tied: bool | None) -> str | None:
    return None if position is None else f"{'T' if tied else ''}{position}"


def _with_rounds(rows: Sequence) -> list[tuple[Any, tuple, list[dict]]]:
    """Rows of (parent, *extra, round number, strokes, status) from an outer join, as (parent, extra, rounds) per
    parent in first-seen order, with the rounds in round order."""
    grouped: dict[int, tuple[Any, tuple, list[dict]]] = {}
    for parent, *rest in rows:
        *extra, number, strokes, status = rest
        entry = grouped.setdefault(parent.id, (parent, tuple(extra), []))
        if number is not None:
            entry[2].append({"round_number": number, "strokes": strokes, "status": status})
    for _, _, rounds in grouped.values():
        rounds.sort(key=lambda r: r["round_number"])
    return list(grouped.values())


def _historical_events(session: Session, *, seasons: Sequence[str] | None = None,
                       event_ids: Sequence[str] | None = None) -> list[tuple[int, dict]]:
    """(internal id, event) pairs, in date order, in two queries."""
    def count(column: Any, parent: Any) -> Any:
        return select(func.count(column)).where(parent == HistEvent.id).correlate(HistEvent).scalar_subquery()

    stmt = (select(HistEvent, Season.label, SourceDocument.url,
                   count(HistTeamResult.id, HistTeamResult.hist_event_id),
                   count(HistPlayerResult.id, HistPlayerResult.hist_event_id),
                   count(HistUnresolvedPlayerResult.id, HistUnresolvedPlayerResult.hist_event_id))
            .join(Season, Season.id == HistEvent.season_id)
            .join(SourceDocument, SourceDocument.id == HistEvent.source_document_id))
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    if event_ids is not None:
        stmt = stmt.where(HistEvent.slug.in_(event_ids))
    rows = session.execute(stmt.order_by(HistEvent.start_date, HistEvent.slug)).all()
    ucd: dict[int, tuple[HistTeamResult, list[dict]]] = {}
    if rows:
        for team, _, rounds in _with_rounds(session.execute(
            select(HistTeamResult, HistTeamRound.round_number, HistTeamRound.strokes, HistTeamRound.status)
            .outerjoin(HistTeamRound, HistTeamRound.hist_team_result_id == HistTeamResult.id)
            .where(HistTeamResult.hist_event_id.in_([e.id for e, *_ in rows]), HistTeamResult.is_uc_davis)
            .order_by(HistTeamResult.hist_event_id, HistTeamResult.listing_order)
        ).all()):
            ucd.setdefault(team.hist_event_id, (team, rounds))
    events = []
    for e, label, url, field_size, n_players, n_held in rows:
        team, rounds = ucd.get(e.id, (None, []))
        events.append((e.id, {
            "event_id": e.slug, "season": label, "name": e.name, "start_date": e.start_date, "end_date": e.end_date,
            "venue": e.venue_text, "course": e.course_text, "rounds": e.rounds, "par_per_round": e.par_per_round,
            "par_source": e.par_source, "review_status": e.review_status, "review_note": e.review_note,
            "source_url": url, "field_size": field_size,
            "uc_davis_finish": _finish_label(team.position, team.is_tied) if team else None,
            "uc_davis_round_strokes": [r["strokes"] for r in rounds] if team else [],
            "uc_davis_total_strokes": team.total_strokes if team else None,
            "uc_davis_total_to_par": team.total_to_par if team else None,
            "uc_davis_player_count": n_players, "unresolved_entry_count": n_held,
        }))
    return events


def list_historical_events(session: Session, *, seasons: Sequence[str] | None = None,
                           event_ids: Sequence[str] | None = None) -> list[dict]:
    """Historical events with their provenance, review status, field size and UC Davis team finish."""
    return [event for _, event in _historical_events(session, seasons=seasons, event_ids=event_ids)]


def get_historical_event(session: Session, event_id: str) -> dict | None:
    """One historical event with every team row (team level only), UC Davis player results and held entries."""
    found = _historical_events(session, event_ids=[event_id])
    if not found:
        return None
    hist_id, event = found[0]

    event["teams"] = []
    for t, (clippd_id,), rounds in _with_rounds(session.execute(
        select(HistTeamResult, SchoolTeam.clippd_school_id, HistTeamRound.round_number, HistTeamRound.strokes,
               HistTeamRound.status)
        .outerjoin(SchoolTeam, SchoolTeam.id == HistTeamResult.school_team_id)
        .outerjoin(HistTeamRound, HistTeamRound.hist_team_result_id == HistTeamResult.id)
        .where(HistTeamResult.hist_event_id == hist_id).order_by(HistTeamResult.listing_order)
    ).all()):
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

    players = _with_rounds(session.execute(
        select(HistPlayerResult, Player.full_name, HistPlayerRound.round_number, HistPlayerRound.strokes, HistPlayerRound.status)
        .join(Player, Player.id == HistPlayerResult.player_id)
        .outerjoin(HistPlayerRound, HistPlayerRound.hist_player_result_id == HistPlayerResult.id)
        .where(HistPlayerResult.hist_event_id == hist_id)
    ).all())
    event["players"] = [
        {"player_id": p.player_id, "player_name": name, "name_as_printed": p.name_as_printed, "identity_basis": p.identity_basis,
         "entry_type": p.entry_type, "position_text": p.position_text, "position": p.position, "is_tied": p.is_tied,
         "rounds": rounds, "total_strokes": p.total_strokes, "total_to_par": p.total_to_par}
        for p, (name,), rounds in sorted(players, key=lambda row: (row[0].position is None, row[0].position or 0, row[1][0]))
    ]

    held = _with_rounds(session.execute(
        select(HistUnresolvedPlayerResult, HistUnresolvedPlayerRound.round_number, HistUnresolvedPlayerRound.strokes,
               HistUnresolvedPlayerRound.status)
        .outerjoin(HistUnresolvedPlayerRound,
                   HistUnresolvedPlayerRound.hist_unresolved_player_result_id == HistUnresolvedPlayerResult.id)
        .where(HistUnresolvedPlayerResult.hist_event_id == hist_id)
    ).all())
    event["unresolved_entries"] = [
        {"name_as_printed": h.name_as_printed, "identity_status": "held", "entry_type": h.entry_type,
         "position_text": h.position_text, "position": h.position, "is_tied": h.is_tied, "rounds": rounds,
         "total_strokes": h.total_strokes, "total_to_par": h.total_to_par, "hold_reason": h.hold_reason}
        for h, _, rounds in sorted(held, key=lambda row: (row[0].position is None, row[0].position or 0, row[0].name_as_printed))
    ]
    return event


def historical_player_results(session: Session, player_id: int, *, seasons: Sequence[str] | None = None) -> list[dict]:
    """A roster player's results in historical events (round totals), in date order, in one query."""
    stmt = (select(HistPlayerResult, HistEvent, Season.label, HistPlayerRound.round_number, HistPlayerRound.strokes,
                   HistPlayerRound.status)
            .join(HistEvent, HistEvent.id == HistPlayerResult.hist_event_id)
            .join(Season, Season.id == HistEvent.season_id)
            .outerjoin(HistPlayerRound, HistPlayerRound.hist_player_result_id == HistPlayerResult.id)
            .where(HistPlayerResult.player_id == player_id))
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    rows = _with_rounds(session.execute(stmt.order_by(HistEvent.start_date, HistEvent.slug)).all())
    return [
        {"event_id": e.slug, "event_name": e.name, "season": label, "start_date": e.start_date, "end_date": e.end_date,
         "name_as_printed": r.name_as_printed, "identity_basis": r.identity_basis, "entry_type": r.entry_type,
         "position_text": r.position_text, "position": r.position, "is_tied": r.is_tied, "rounds": rounds,
         "total_strokes": r.total_strokes, "total_to_par": r.total_to_par, "par_per_round": e.par_per_round,
         "par_source": e.par_source}
        for r, (e, label), rounds in rows
    ]


def load_historical_team_results(session: Session, *, seasons: Sequence[str] | None = None,
                                 ) -> tuple[list[TeamResultRecord], dict[str, dict]]:
    """Every team row of the historical events as team-level records, in the same shape as Clippd team results, so
    the same team analytics apply; plus per event the details a timeline needs. One query.

    Rounds are the printed team round totals. Their score to par is unknown (the PDFs do not print how many scores
    count), so it is None. Schools without an unambiguous Clippd id get an id that is unique within the event."""
    stmt = (select(HistTeamResult, HistEvent, Season.label, SchoolTeam.clippd_school_id, HistTeamRound.round_number,
                   HistTeamRound.strokes, HistTeamRound.status)
            .join(HistEvent, HistEvent.id == HistTeamResult.hist_event_id)
            .join(Season, Season.id == HistEvent.season_id)
            .outerjoin(SchoolTeam, SchoolTeam.id == HistTeamResult.school_team_id)
            .outerjoin(HistTeamRound, HistTeamRound.hist_team_result_id == HistTeamResult.id))
    if seasons is not None:
        stmt = stmt.where(Season.label.in_(seasons))
    records: list[TeamResultRecord] = []
    events: dict[str, dict] = {}
    for t, (e, label, clippd_id), rounds in _with_rounds(session.execute(
            stmt.order_by(HistEvent.start_date, HistEvent.slug, HistTeamResult.listing_order)).all()):
        meta = events.setdefault(e.slug, {
            "end_date": e.end_date, "venue": e.venue_text, "course": e.course_text, "rounds": e.rounds,
            "par_per_round": e.par_per_round, "review_status": e.review_status, "review_note": e.review_note,
            "source_discrepancies": []})
        if t.review_status == "source_discrepancy":
            meta["source_discrepancies"].append({"school_name": t.school_name_reported, "note": t.review_note})
        records.append(TeamResultRecord(
            tournament_id=e.slug, tournament_name=e.name, season=label, tournament_start=e.start_date,
            school_id=UC_DAVIS_SCHOOL_ID if t.is_uc_davis else (clippd_id or f"pdf-row-{t.listing_order}"),
            school_name=t.school_name_reported, team_label="", position=t.position, is_tied=bool(t.is_tied),
            rounds=tuple(TeamRoundRecord(round_number=r["round_number"], strokes=r["strokes"], to_par=None)
                         for r in rounds if r["status"] == "recorded" and r["strokes"] is not None),
            total_strokes=t.total_strokes, total_to_par=t.total_to_par,
        ))
    return records, events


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
