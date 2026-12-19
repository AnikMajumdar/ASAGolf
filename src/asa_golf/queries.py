"""Database queries that build analytics records. All database access for analytics lives here.

Only hole-level rounds are loaded: a round is read through its `hole_score` rows, so a round without hole
scores (for example a future round-total-only record) can never enter hole-level analytics. A round is only
loaded when its player is on the UC Davis roster for that tournament's season.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, func, select, true
from sqlalchemy.orm import Session

from .analytics.records import HoleResult, PlayerRoundRecord, TeamResultRecord, TeamRoundRecord
from .models import (
    Course,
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
    """Every season with counts of tournaments, UC Davis rounds, team results and roster players."""
    tournaments = dict(session.execute(select(Tournament.season_id, func.count(Tournament.id)).group_by(Tournament.season_id)).all())
    rounds = dict(session.execute(
        select(Tournament.season_id, func.count(RoundScore.id)).join(RoundScore, RoundScore.tournament_id == Tournament.id)
        .group_by(Tournament.season_id)).all())
    teams = dict(session.execute(
        select(Tournament.season_id, func.count(TeamResult.id)).join(TeamResult, TeamResult.tournament_id == Tournament.id)
        .group_by(Tournament.season_id)).all())
    roster = dict(session.execute(select(RosterMembership.season_id, func.count()).group_by(RosterMembership.season_id)).all())
    return [
        {"label": s.label, "start_year": s.start_year, "tournaments": tournaments.get(s.id, 0), "player_rounds": rounds.get(s.id, 0),
         "team_results": teams.get(s.id, 0), "roster_players": roster.get(s.id, 0)}
        for s in session.scalars(select(Season).order_by(Season.start_year))
    ]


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
    """UC Davis players with their roster seasons and round counts. Only roster members are listed."""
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
    return [
        {"player_id": pid, "name": names[pid], "roster_seasons": memberships[pid], "rounds": round_counts.get(pid, 0)}
        for pid in sorted(names, key=lambda p: names[p])
        if seasons is None or set(seasons) & set(memberships[pid])
    ]


def get_player(session: Session, player_id: int) -> dict | None:
    """A UC Davis player who is on at least one roster, or None."""
    return next((p for p in list_players(session) if p["player_id"] == player_id), None)
