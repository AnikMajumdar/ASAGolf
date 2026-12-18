"""Database queries that build analytics records. All database access for analytics lives here.

Only hole-level rounds are loaded: a round is read through its `hole_score` rows, so a round without hole
scores (for example a future round-total-only record) can never enter hole-level analytics. A round is only
loaded when its player is on the UC Davis roster for that tournament's season.
"""

from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import and_, select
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

    round_rows = session.execute(
        select(TeamRoundResult).where(TeamRoundResult.team_result_id.in_([row[0].id for row in rows]))
    ).scalars() if rows else []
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
