"""API routes. Each route loads records through `asa_golf.queries` and calls the analytics engine.

Identifiers are natural keys: Clippd tournament ids, Clippd course ids, historical event slugs, and database
player ids, which ingestion never recreates. Competitors appear only as schools in team results; no route
returns competitor player data, because none is stored.

The `/historical` routes serve the 2021-22 and 2022-23 round totals, which have no hole scores. They never feed
the hole-level routes. Results whose identity is held appear only in an event's `unresolved_entries`.
"""

import re
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..analytics import (
    UC_DAVIS_SCHOOL_ID,
    HoleRanking,
    HoleStats,
    PlayerTrend,
    ScoringBreakdown,
    SegmentAnalysis,
    TeamSummary,
    TeamTournamentResult,
    compare_players,
    field_average_per_counting_score,
    filter_rounds,
    hole_stats,
    player_trend,
    rank_holes,
    round_total_summary,
    scoring_by_par_type,
    segment_analysis,
    team_summary,
    team_tournament_result,
)
from ..models import Course
from ..queries import (
    data_version,
    get_historical_event,
    get_player,
    historical_player_results,
    list_historical_events,
    list_players,
    list_tournaments,
    load_player_rounds,
    load_round_total_records,
    load_team_results,
    season_overview,
)
from .database import DatabaseNotConfigured, get_engine, get_session, open_read_only_session
from .models import (
    Envelope,
    ErrorResponse,
    Health,
    HistoricalEventDetail,
    HistoricalEventItem,
    HistoricalPlayerEvent,
    HistoricalPlayerOut,
    Meta,
    PlayerItem,
    PlayerList,
    PlayerSummaryOut,
    SeasonItem,
    TournamentItem,
)
from .security import current_viewer

API_VERSION = "1.1.0"
SEASON_PATTERN = re.compile(r"^\d{4}-\d{2}$")
ID_PATTERN = r"^[A-Za-z0-9:_-]{1,40}$"
EVENT_ID_PATTERN = r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]{1,100}$"

ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "oidc mode: missing, invalid or expired access token"},
    403: {"model": ErrorResponse, "description": "Request not made on this machine (local_only), or no role that may read"},
    404: {"model": ErrorResponse, "description": "Unknown player, tournament, course or historical event"},
    422: {"model": ErrorResponse, "description": "Invalid filter or parameter"},
    503: {"model": ErrorResponse, "description": "Database not configured or unreachable, or identity provider unreachable"},
}
router = APIRouter(prefix="/api/v1", dependencies=[Depends(current_viewer)], responses=ERRORS)


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message


class HoleReport(BaseModel):
    holes: list[HoleStats]
    rankings: list[HoleRanking]


def season_filter(
    season: Annotated[list[str] | None, Query(description="Season label such as 2024-25; repeat for several")] = None,
) -> list[str] | None:
    if season is None:
        return None
    bad = [s for s in season if not SEASON_PATTERN.match(s)]
    if bad:
        raise ApiError(422, "invalid_season", f"season must look like 2024-25, got: {', '.join(bad)}")
    return sorted(set(season))


SessionDep = Annotated[Session, Depends(get_session)]
Seasons = Annotated[list[str] | None, Depends(season_filter)]
EntryType = Annotated[Literal["team", "individual"] | None,
                      Query(description="Only lineup (team) or individual entries; both when omitted")]
PlayerFilter = Annotated[int | None, Query(ge=1, description="Limit to one UC Davis player")]
TournamentFilter = Annotated[str | None, Query(pattern=ID_PATTERN, description="Clippd tournament id")]
TournamentPath = Annotated[str, Path(pattern=ID_PATTERN, description="Clippd tournament id, e.g. 234273")]
PlayerPath = Annotated[int, Path(ge=1, description="Player id from /players")]
CoursePath = Annotated[str, Path(pattern=ID_PATTERN, description="Clippd course id, e.g. EB-USA-207")]
EventPath = Annotated[str, Path(pattern=EVENT_ID_PATTERN,
                                description="Historical event id from /historical/events, e.g. 2022-10-21-stanford-intercollegiate")]


def envelope(session: Session, data: Any, **filters: Any) -> Envelope:
    return Envelope(data=data, meta=Meta(filters={k: v for k, v in filters.items() if v is not None},
                                         data_version=data_version(session), generated_at=datetime.now(timezone.utc)))


def require_player(session: Session, player_id: int) -> dict:
    player = get_player(session, player_id)
    if player is None:
        raise ApiError(404, "player_not_found", f"no UC Davis roster player with id {player_id}")
    return player


def require_tournament(session: Session, tournament_id: str) -> dict:
    found = list_tournaments(session, tournament_ids=[tournament_id])
    if not found:
        raise ApiError(404, "tournament_not_found", f"no tournament with id {tournament_id}")
    return found[0]


@router.get("/health", response_model=Health, responses={503: {"model": Health}}, tags=["system"])
def health(request: Request) -> Health | JSONResponse:
    try:
        with open_read_only_session(get_engine(request)) as session:
            session.execute(text("select 1"))
    except DatabaseNotConfigured:
        return JSONResponse(status_code=503, content=Health(status="degraded", database="not_configured",
                                                            api_version=API_VERSION).model_dump())
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content=Health(status="degraded", database="unavailable",
                                                            api_version=API_VERSION).model_dump())
    return Health(status="ok", database="ok", api_version=API_VERSION)


@router.get("/seasons", response_model=Envelope[list[SeasonItem]], tags=["catalog"])
def seasons(session: SessionDep) -> Envelope:
    return envelope(session, [SeasonItem(**s) for s in season_overview(session)])


@router.get("/tournaments", response_model=Envelope[list[TournamentItem]], tags=["catalog"])
def tournaments(session: SessionDep, season: Seasons) -> Envelope:
    finishes = {t.tournament_id: t.finish_label for t in team_summary(load_team_results(session, seasons=season)).tournaments}
    items = [TournamentItem(**t, uc_davis_finish=finishes.get(t["tournament_id"]))
             for t in list_tournaments(session, seasons=season)]
    return envelope(session, items, season=season)


@router.get("/players", response_model=Envelope[PlayerList], tags=["players"])
def players(session: SessionDep, season: Seasons) -> Envelope:
    listed = [PlayerItem(**p) for p in list_players(session, seasons=season)]
    comparison = compare_players(load_player_rounds(session, seasons=season))
    return envelope(session, PlayerList(players=listed, comparison=comparison), season=season)


def _player_trend(session: Session, player: dict, seasons: list[str] | None) -> PlayerTrend:
    rounds = load_player_rounds(session, player_ids=[player["player_id"]])
    teams = load_team_results(session, tournament_ids=sorted({r.tournament_id for r in rounds})) if rounds else []
    field = field_average_per_counting_score(teams, exclude_school_id=UC_DAVIS_SCHOOL_ID)
    return player_trend(rounds, player["player_id"], seasons=seasons, field_averages=field, player_name=player["name"])


@router.get("/players/{player_id}/summary", response_model=Envelope[PlayerSummaryOut], tags=["players"])
def player_summary(player_id: PlayerPath, session: SessionDep, season: Seasons) -> Envelope:
    player = require_player(session, player_id)
    trend = _player_trend(session, player, season)
    historical = historical_player_results(session, player_id, seasons=season)
    summary = PlayerSummaryOut(
        player_id=player_id, name=player["name"], roster_seasons=player["roster_seasons"],
        seasons_with_rounds=list(trend.seasons), n_rounds=trend.n_rounds, n_tournaments=len(trend.tournaments),
        scoring_average=trend.scoring_average, average_to_par=trend.average_to_par,
        average_strokes_vs_field=trend.average_strokes_vs_field, consistency=trend.consistency, warnings=list(trend.warnings),
        historical_events=len(historical),
        historical_rounds=sum(r["strokes"] is not None for e in historical for r in e["rounds"]),
    )
    return envelope(session, summary, player_id=player_id, season=season)


@router.get("/players/{player_id}/trends", response_model=Envelope[PlayerTrend], tags=["players"])
def player_trends(player_id: PlayerPath, session: SessionDep, season: Seasons) -> Envelope:
    player = require_player(session, player_id)
    return envelope(session, _player_trend(session, player, season), player_id=player_id, season=season)


@router.get("/players/{player_id}/scoring", response_model=Envelope[ScoringBreakdown], tags=["players"])
def player_scoring(player_id: PlayerPath, session: SessionDep, season: Seasons, tournament_id: TournamentFilter = None) -> Envelope:
    require_player(session, player_id)
    rounds = load_player_rounds(session, player_ids=[player_id], seasons=season,
                                tournament_ids=[tournament_id] if tournament_id else None)
    return envelope(session, scoring_by_par_type(rounds, cluster_by="round"), player_id=player_id, season=season,
                    tournament_id=tournament_id)


@router.get("/team/results", response_model=Envelope[TeamSummary], tags=["team"])
def team_results(session: SessionDep, season: Seasons) -> Envelope:
    return envelope(session, team_summary(load_team_results(session, seasons=season)), season=season)


def _team_rounds(session: Session, season: list[str] | None, tournament_id: str | None, player_id: int | None,
                 entry_type: Literal["team", "individual"] | None) -> list:
    if player_id is not None:
        require_player(session, player_id)
    rounds = load_player_rounds(session, seasons=season, tournament_ids=[tournament_id] if tournament_id else None,
                                player_ids=[player_id] if player_id else None)
    return filter_rounds(rounds, entry_types=[entry_type] if entry_type else None)


@router.get("/team/scoring", response_model=Envelope[ScoringBreakdown], tags=["team"])
def team_scoring(session: SessionDep, season: Seasons, tournament_id: TournamentFilter = None,
                 entry_type: EntryType = None) -> Envelope:
    rounds = _team_rounds(session, season, tournament_id, None, entry_type)
    return envelope(session, scoring_by_par_type(rounds), season=season, tournament_id=tournament_id, entry_type=entry_type)


@router.get("/team/segments", response_model=Envelope[SegmentAnalysis], tags=["team"])
def team_segments(session: SessionDep, season: Seasons, tournament_id: TournamentFilter = None,
                  player_id: PlayerFilter = None, entry_type: EntryType = None) -> Envelope:
    rounds = _team_rounds(session, season, tournament_id, player_id, entry_type)
    return envelope(session, segment_analysis(rounds), season=season, tournament_id=tournament_id, player_id=player_id,
                    entry_type=entry_type)


@router.get("/tournaments/{tournament_id}/team-results", response_model=Envelope[TeamTournamentResult], tags=["tournaments"])
def tournament_team_results(tournament_id: TournamentPath, session: SessionDep) -> Envelope:
    require_tournament(session, tournament_id)
    result = team_tournament_result(load_team_results(session, tournament_ids=[tournament_id]))
    if result is None:
        raise ApiError(404, "team_result_not_found", f"no UC Davis team result for tournament {tournament_id}")
    return envelope(session, result, tournament_id=tournament_id)


@router.get("/tournaments/{tournament_id}/segments", response_model=Envelope[SegmentAnalysis], tags=["tournaments"])
def tournament_segments(tournament_id: TournamentPath, session: SessionDep, player_id: PlayerFilter = None,
                        entry_type: EntryType = None) -> Envelope:
    require_tournament(session, tournament_id)
    rounds = _team_rounds(session, None, tournament_id, player_id, entry_type)
    return envelope(session, segment_analysis(rounds), tournament_id=tournament_id, player_id=player_id, entry_type=entry_type)


def _hole_report(rounds: list, min_scores: int) -> HoleReport:
    holes = hole_stats(rounds)
    return HoleReport(holes=holes, rankings=rank_holes(holes, min_scores=min_scores))


MinScores = Annotated[int, Query(ge=1, le=1000, description="Fewest scores for a hole to be ranked")]


@router.get("/tournaments/{tournament_id}/holes", response_model=Envelope[HoleReport], tags=["tournaments"])
def tournament_holes(tournament_id: TournamentPath, session: SessionDep, player_id: PlayerFilter = None,
                     entry_type: EntryType = None, min_scores: MinScores = 5) -> Envelope:
    require_tournament(session, tournament_id)
    rounds = _team_rounds(session, None, tournament_id, player_id, entry_type)
    return envelope(session, _hole_report(rounds, min_scores), tournament_id=tournament_id, player_id=player_id,
                    entry_type=entry_type, min_scores=min_scores)


@router.get("/courses/{course_id}/holes", response_model=Envelope[HoleReport], tags=["courses"])
def course_holes(course_id: CoursePath, session: SessionDep, season: Seasons, player_id: PlayerFilter = None,
                 entry_type: EntryType = None, min_scores: MinScores = 5) -> Envelope:
    if session.scalar(select(Course.id).where(Course.clippd_course_id == course_id)) is None:
        raise ApiError(404, "course_not_found", f"no course with id {course_id}")
    rounds = [r for r in _team_rounds(session, season, None, player_id, entry_type) if r.course_id == course_id]
    return envelope(session, _hole_report(rounds, min_scores), course_id=course_id, season=season, player_id=player_id,
                    entry_type=entry_type, min_scores=min_scores)


class HoleScore(BaseModel):
    hole_number: int
    par: int
    yards: int | None
    strokes: int
    to_par: int
    score_type: str
    play_position: int | None  # 1 = first hole played; None when the starting hole is unknown


class Scorecard(BaseModel):
    player_id: int
    player_name: str
    round_number: int
    course_id: str
    course_name: str
    entry_type: str
    starting_hole: int | None
    strokes: int
    par: int
    to_par: int
    complete: bool
    holes: list[HoleScore]  # in hole-number order; play_position gives the order they were played


@router.get("/tournaments/{tournament_id}/scorecards", response_model=Envelope[list[Scorecard]], tags=["tournaments"])
def tournament_scorecards(tournament_id: TournamentPath, session: SessionDep, player_id: PlayerFilter = None,
                          round_number: Annotated[int | None, Query(ge=1, le=10)] = None) -> Envelope:
    """Hole-by-hole scorecards of UC Davis players in one tournament."""
    require_tournament(session, tournament_id)
    if player_id is not None:
        require_player(session, player_id)
    rounds = load_player_rounds(session, tournament_ids=[tournament_id], player_ids=[player_id] if player_id else None)
    cards = []
    for r in sorted(rounds, key=lambda r: (r.round_number, r.player_name)):
        if round_number is not None and r.round_number != round_number:
            continue
        order = r.holes_in_play_order()
        position = {h.hole_number: i for i, h in enumerate(order, start=1)} if order else {}
        cards.append(Scorecard(
            player_id=r.player_id, player_name=r.player_name, round_number=r.round_number, course_id=r.course_id,
            course_name=r.course_name, entry_type=r.entry_type, starting_hole=r.starting_hole, strokes=r.strokes,
            par=r.par, to_par=r.to_par, complete=r.is_complete,
            holes=[HoleScore(hole_number=h.hole_number, par=h.par, yards=h.yards, strokes=h.strokes, to_par=h.to_par,
                             score_type=h.score_type, play_position=position.get(h.hole_number))
                   for h in sorted(r.holes, key=lambda h: h.hole_number)],
        ))
    return envelope(session, cards, tournament_id=tournament_id, player_id=player_id, round_number=round_number)


# --- Historical round totals (2021-22, 2022-23) -------------------------------------------------------------

@router.get("/historical/events", response_model=Envelope[list[HistoricalEventItem]], tags=["historical"])
def historical_events(session: SessionDep, season: Seasons) -> Envelope:
    """Events from the official result PDFs: round totals only, no hole data."""
    items = [HistoricalEventItem(**e) for e in list_historical_events(session, seasons=season)]
    return envelope(session, items, season=season)


@router.get("/historical/events/{event_id}", response_model=Envelope[HistoricalEventDetail], tags=["historical"])
def historical_event(event_id: EventPath, session: SessionDep) -> Envelope:
    """Every team row (team level only), UC Davis player results, and UC Davis results whose identity is held."""
    event = get_historical_event(session, event_id)
    if event is None:
        raise ApiError(404, "historical_event_not_found", f"no historical event with id {event_id}")
    return envelope(session, HistoricalEventDetail(**event), event_id=event_id)


@router.get("/historical/players/{player_id}", response_model=Envelope[HistoricalPlayerOut], tags=["historical"])
def historical_player(player_id: PlayerPath, session: SessionDep, season: Seasons) -> Envelope:
    """A roster player's round-total results, with a summary that treats each event as one independent unit."""
    player = require_player(session, player_id)
    out = HistoricalPlayerOut(
        player_id=player_id, name=player["name"], roster_seasons=player["roster_seasons"],
        events=[HistoricalPlayerEvent(**e) for e in historical_player_results(session, player_id, seasons=season)],
        summary=round_total_summary(load_round_total_records(session, seasons=season, player_ids=[player_id])),
    )
    return envelope(session, out, player_id=player_id, season=season)
