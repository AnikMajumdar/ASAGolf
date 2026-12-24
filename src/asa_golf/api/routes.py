"""API routes. Each route loads records through `asa_golf.queries` and calls the analytics engine.

Identifiers are natural keys: Clippd tournament ids, Clippd course ids, historical event slugs, and database
player ids, which ingestion never recreates. Competitors appear only as schools in team results; no route
returns competitor player data, because none is stored.

The `/historical` routes serve the 2021-22 and 2022-23 round totals, which have no hole scores. They never feed
the hole-level routes. Results whose identity is held appear only in an event's `unresolved_entries`.
"""

import re
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.dependencies.models import Dependant
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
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
from ..analytics.round_totals import RoundTotalRecord
from ..data_quality import source_discrepancy_note, tournament_notes
from ..ingest import season_for
from ..models import Course
from ..queries import (
    data_version,
    dataset_status,
    get_historical_event,
    get_player,
    historical_player_results,
    list_historical_events,
    list_players,
    list_tournaments,
    load_historical_team_results,
    load_player_rounds,
    load_round_total_records,
    load_team_results,
    season_overview,
)
from .authorization import permissions_for
from .database import DatabaseNotConfigured, get_engine, get_session, open_read_only_session
from .errors import ApiError
from .models import (
    Coverage,
    DatabaseState,
    Dataset,
    DatasetStatus,
    Envelope,
    ErrorResponse,
    Health,
    HistoricalEventDetail,
    HistoricalEventItem,
    HistoricalPlayerEvent,
    HistoricalPlayerItem,
    HistoricalPlayerOut,
    Me,
    Meta,
    Pagination,
    PlayerItem,
    PlayerList,
    PlayerSummaryOut,
    PoolStatus,
    Probe,
    RateLimitStatus,
    Runtime,
    SeasonCoverage,
    SeasonItem,
    TeamPeriodSummary,
    TeamTimeline,
    TimelineEvent,
    TimelineRound,
    TournamentItem,
)

API_VERSION = "1.4.0"
SEASON_PATTERN = re.compile(r"^\d{4}-\d{2}$")
ID_PATTERN = r"^[A-Za-z0-9:_-]{1,40}$"
EVENT_ID_PATTERN = r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]{1,100}$"
DEFAULT_LIMIT, MAX_LIMIT = 100, 500
READINESS_CACHE_SECONDS = 2.0  # probes may come often; the database is asked at most this often

ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "staging: the Host header is not an allowed host name (invalid_host)"},
    401: {"model": ErrorResponse, "description": "oidc mode: missing, invalid or expired access token"},
    403: {"model": ErrorResponse, "description": "local environment: request not made on this machine (local_only); "
                                                 "or the account's roles do not allow this resource (forbidden)"},
    404: {"model": ErrorResponse, "description": "Unknown player, tournament, course or historical event"},
    422: {"model": ErrorResponse, "description": "Invalid or unknown parameter"},
    429: {"model": ErrorResponse, "description": "Rate limit reached (rate_limited); the Retry-After header gives "
                                                 "the seconds to wait"},
    500: {"model": ErrorResponse, "description": "Unexpected error (internal_error); no details are given"},
    503: {"model": ErrorResponse, "description": "Database not configured, unreachable or busy, or identity "
                                                 "provider unreachable"},
}


def _query_names(dependant: Dependant) -> frozenset[str]:
    names = {param.alias for param in dependant.query_params}
    for sub in dependant.dependencies:
        names |= _query_names(sub)
    return frozenset(names)


def _query_parameters(route: APIRoute) -> frozenset[str]:
    cached = getattr(route, "_accepted_query_parameters", None)
    if cached is None:
        cached = _query_names(route.dependant)
        setattr(route, "_accepted_query_parameters", cached)
    return cached


def reject_unknown_parameters(request: Request) -> None:
    """A misspelt filter (`?seson=2024-25`) would otherwise be ignored and return unfiltered data."""
    route = request.scope.get("route")
    if not isinstance(route, APIRoute):
        return
    allowed = _query_parameters(route)
    unknown = sorted(set(request.query_params.keys()) - allowed)
    if unknown:
        accepted = ", ".join(sorted(allowed)) or "none"
        raise ApiError(422, "unknown_parameter", f"unknown query parameter: {', '.join(unknown)} (accepted: {accepted})")


router = APIRouter(prefix="/api/v1", responses=ERRORS)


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
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT, description=f"Most items to return (at most {MAX_LIMIT})")]
Offset = Annotated[int, Query(ge=0, le=100_000, description="Items to skip")]
Order = Annotated[Literal["asc", "desc"], Query(description="Date order: asc (oldest first) or desc (newest first)")]
DatasetFilter = Annotated[Dataset | None, Query(
    description="hole_level (Clippd, hole by hole) or round_totals (official PDFs); both when omitted")]


def page(items: list, limit: int, offset: int) -> tuple[list, Pagination]:
    chunk = items[offset:offset + limit]
    return chunk, Pagination(limit=limit, offset=offset, total=len(items), returned=len(chunk))


def envelope(session: Session, data: Any, *, pagination: Pagination | None = None, **filters: Any) -> Envelope:
    return Envelope(data=data, meta=Meta(filters={k: v for k, v in filters.items() if v is not None},
                                         data_version=data_version(session), generated_at=datetime.now(timezone.utc),
                                         pagination=pagination))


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


def _database_state(request: Request) -> DatabaseState:
    try:
        with open_read_only_session(get_engine(request)) as session:
            session.execute(text("select 1"))
    except DatabaseNotConfigured:
        return "not_configured"
    except PoolTimeout:
        return "busy"
    except SQLAlchemyError:
        return "unavailable"
    return "ok"


@router.get("/livez", response_model=Probe, tags=["system"], openapi_extra={"security": []})
def livez() -> Probe:
    """Liveness for the host's health check: the process answers. No token needed; the database is not asked."""
    return Probe(status="ok")


_readiness_lock = threading.Lock()


@router.get("/readyz", response_model=Probe, responses={503: {"model": Probe}}, tags=["system"],
            openapi_extra={"security": []})
def readyz(request: Request) -> Probe | JSONResponse:
    """Readiness: the database answers. No token needed and no detail given (see /health). Cached for two seconds."""
    state = request.app.state
    with _readiness_lock:
        checked_at, ready = getattr(state, "readiness", (float("-inf"), False))
        if time.monotonic() - checked_at > READINESS_CACHE_SECONDS:
            ready = _database_state(request) == "ok"
            state.readiness = (time.monotonic(), ready)
    if ready:
        return Probe(status="ready")
    return JSONResponse(status_code=503, content=Probe(status="not_ready").model_dump())


@router.get("/health", response_model=Health, responses={503: {"model": Health}}, tags=["system"])
def health(request: Request) -> Health | JSONResponse:
    """Liveness and database reachability. Returns 503 with status 'degraded' when the database is unavailable."""
    database = _database_state(request)
    if database != "ok":
        return JSONResponse(status_code=503, content=Health(status="degraded", database=database,
                                                            api_version=API_VERSION).model_dump())
    return Health(status="ok", database="ok", api_version=API_VERSION)


@router.get("/me", response_model=Me, tags=["system"])
def me(request: Request) -> Me:
    """Who the API takes the caller to be, from the verified token, and what the caller's roles allow now. The
    dashboard uses it to choose what to show; the API itself enforces every permission on every route."""
    viewer, athlete_access = request.state.viewer, request.app.state.settings.athlete_access
    return Me(id=viewer.id, auth_method=viewer.auth_method, roles=list(viewer.roles),
              permissions=sorted(permissions_for(viewer, athlete_access)),
              athlete_access="enabled" if athlete_access else "disabled", player_id=viewer.player_id)


def _pool_status(request: Request) -> PoolStatus | None:
    engine, pool_settings = request.app.state.engine, request.app.state.settings.pool
    if engine is None:
        return None
    pool = engine.pool

    def count(name: str) -> int | None:
        method = getattr(pool, name, None)
        return method() if callable(method) else None

    return PoolStatus(size=pool_settings.size, max_overflow=pool_settings.max_overflow,
                      timeout_seconds=pool_settings.timeout_seconds, checked_out=count("checkedout"),
                      idle=count("checkedin"), overflow=count("overflow"))


@router.get("/admin/runtime", response_model=Runtime, tags=["admin"])
def admin_runtime(request: Request) -> Runtime:
    """The running instance's configuration and load: database pool use and rate limits. No secrets."""
    state = request.app.state
    settings, limiter = state.settings, state.rate_limiter
    return Runtime(
        api_version=API_VERSION, environment=settings.environment, auth_mode=state.authenticator.mode,
        athlete_access="enabled" if settings.athlete_access else "disabled", started_at=state.started_at,
        uptime_seconds=round((datetime.now(timezone.utc) - state.started_at).total_seconds(), 1),
        database_pool=_pool_status(request),
        rate_limits=RateLimitStatus(enabled=settings.rate_limits.enabled, instances=settings.rate_limits.instances,
                                    per_instance={c: str(settings.rate_limits.rate(c)) for c in settings.rate_limits.rates},
                                    tracked_buckets=len(limiter.store)),
    )


@router.get("/seasons", response_model=Envelope[list[SeasonItem]], tags=["catalog"])
def seasons(session: SessionDep) -> Envelope:
    """Every season in the database with how much data of each kind it has."""
    return envelope(session, [SeasonItem(**s) for s in season_overview(session)])


def _coverage(overview: list[dict], today: date) -> Coverage:
    current_year, current = season_for(today)
    by_year = {s["start_year"]: s for s in overview}
    with_data = [s for s in overview if s["data_granularity"] != "none"]
    if not with_data:
        return Coverage(first_season_with_data=None, latest_season_with_data=None, current_season=current, seasons=[],
                        missing_seasons=[])
    items = []
    for year in range(min(s["start_year"] for s in with_data), max(current_year, *by_year) + 1):
        stored = by_year.get(year)
        items.append(SeasonCoverage(label=f"{year}-{str(year + 1)[-2:]}", in_database=stored is not None,
                                    data_granularity=stored["data_granularity"] if stored else "none"))
    return Coverage(first_season_with_data=min(with_data, key=lambda s: s["start_year"])["label"],
                    latest_season_with_data=max(with_data, key=lambda s: s["start_year"])["label"], current_season=current,
                    seasons=items, missing_seasons=[s.label for s in items if s.data_granularity == "none"])


@router.get("/dataset", response_model=Envelope[DatasetStatus], tags=["system"])
def dataset(session: SessionDep) -> Envelope:
    """The dataset version and the loads behind it, and which seasons have data (including seasons with none)."""
    status = dataset_status(session)
    status["coverage"] = _coverage(season_overview(session), datetime.now(timezone.utc).date())
    return envelope(session, DatasetStatus(**status))


@router.get("/tournaments", response_model=Envelope[list[TournamentItem]], tags=["catalog"])
def tournaments(session: SessionDep, season: Seasons, order: Order = "asc", limit: Limit = DEFAULT_LIMIT,
                offset: Offset = 0) -> Envelope:
    """Hole-level (Clippd) tournaments with their rounds, UC Davis finish and any data-quality notes."""
    finishes = {t.tournament_id: t.finish_label for t in team_summary(load_team_results(session, seasons=season)).tournaments}
    items = [TournamentItem(**t, uc_davis_finish=finishes.get(t["tournament_id"]), data_quality=tournament_notes(t["tournament_id"]))
             for t in list_tournaments(session, seasons=season)]
    if order == "desc":
        items.reverse()
    chunk, pagination = page(items, limit, offset)
    return envelope(session, chunk, pagination=pagination, season=season, order=order)


@router.get("/players", response_model=Envelope[PlayerList], tags=["players"])
def players(session: SessionDep, season: Seasons) -> Envelope:
    """UC Davis roster players with their round counts, and a hole-level comparison of their scoring."""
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
    """One player's hole-level scoring summary (with sample sizes) and her round-total (historical) counts."""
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
    """One player's hole-level rounds in date order, per-tournament comparisons and her scoring trend."""
    player = require_player(session, player_id)
    return envelope(session, _player_trend(session, player, season), player_id=player_id, season=season)


@router.get("/players/{player_id}/scoring", response_model=Envelope[ScoringBreakdown], tags=["players"])
def player_scoring(player_id: PlayerPath, session: SessionDep, season: Seasons, tournament_id: TournamentFilter = None) -> Envelope:
    """One player's hole-level scoring by par type (par 3, 4 and 5), clustered by round."""
    require_player(session, player_id)
    rounds = load_player_rounds(session, player_ids=[player_id], seasons=season,
                                tournament_ids=[tournament_id] if tournament_id else None)
    return envelope(session, scoring_by_par_type(rounds, cluster_by="round"), player_id=player_id, season=season,
                    tournament_id=tournament_id)


@router.get("/team/results", response_model=Envelope[TeamSummary], tags=["team"])
def team_results(session: SessionDep, season: Seasons) -> Envelope:
    """UC Davis team results in hole-level (Clippd) tournaments, each compared with its field (team level)."""
    return envelope(session, team_summary(load_team_results(session, seasons=season)), season=season)


TIMELINE_METHODOLOGY = [
    "Team level only: every figure compares team results. No individual data of other schools is stored or used.",
    "strokes_vs_field: UC Davis team strokes in a round minus the mean of the other teams' strokes in that round "
    "(negative is better). It compares team totals and is not a player-versus-field statistic.",
    "finish_percentile: (field size - position) / (field size - 1), so 1 means won and 0 means last.",
    "Each event is one independent unit. An interval needs at least 3 events; with fewer the estimate is "
    "'insufficient' and has no interval.",
    "round_totals events come from the official 2021-22 and 2022-23 result PDFs: round totals only, no par for team "
    "rounds, values exactly as printed. hole_level events come from Clippd (2024-25).",
    "Seasons without any event (see /dataset coverage) have no data; they are not zero.",
]


def _period(period: str, summary: TeamSummary, datasets: dict[str, Dataset]) -> TeamPeriodSummary:
    placed = [r for r in summary.tournaments if r.position is not None]
    best = min(placed, key=lambda r: (r.position, r.is_tied), default=None)
    return TeamPeriodSummary(
        period=period, datasets=sorted({datasets[r.tournament_id] for r in summary.tournaments}),
        n_events=summary.n_tournaments, wins=summary.wins, top_three=summary.top_three,
        best_finish=best.finish_label if best else None, average_finish_percentile=summary.average_finish_percentile,
        average_round_vs_field=summary.average_round_vs_field, average_round_to_par=summary.average_round_to_par,
    )


@router.get("/team/timeline", response_model=Envelope[TeamTimeline], tags=["team"])
def team_timeline(session: SessionDep, season: Seasons, dataset: DatasetFilter = None, order: Order = "asc",
                  limit: Limit = DEFAULT_LIMIT, offset: Offset = 0) -> Envelope:
    """Every UC Davis team result of both datasets on one timeline, at team level: finish, field size, strokes and
    strokes versus the field per round, with per-season and overall summaries. Events are paged; summaries cover
    every event that matches the filters."""
    clippd = load_team_results(session, seasons=season) if dataset in (None, "hole_level") else []
    historical, meta = load_historical_team_results(session, seasons=season) if dataset in (None, "round_totals") else ([], {})
    datasets: dict[str, Dataset] = {r.tournament_id: "hole_level" for r in clippd}
    datasets |= {r.tournament_id: "round_totals" for r in historical}
    records = clippd + historical
    summary = team_summary(records)
    tournaments = {t["tournament_id"]: t for t in list_tournaments(session, seasons=season)} if clippd else {}

    def event(result: TeamTournamentResult) -> TimelineEvent:
        tid, kind = result.tournament_id, datasets[result.tournament_id]
        if kind == "hole_level":
            t = tournaments[tid]
            end, venue, review_status, review_note = t["end_date"], t["venue"], None, None
            notes, path = tournament_notes(tid), f"/api/v1/tournaments/{tid}"
        else:
            m = meta[tid]
            end, venue, review_status, review_note = m["end_date"], m["venue"], m["review_status"], m["review_note"]
            notes = [source_discrepancy_note(d["school_name"], d["note"]) for d in m["source_discrepancies"]]
            path = f"/api/v1/historical/events/{tid}"
        vs_field = [r.strokes_vs_field for r in result.rounds if r.strokes_vs_field is not None]
        return TimelineEvent(
            event_id=tid, dataset=kind, detail_path=path, name=result.tournament_name, season=result.season,
            start_date=result.tournament_start, end_date=end, venue=venue, field_size=result.field_size,
            position=result.position, is_tied=result.is_tied, finish_label=result.finish_label,
            finish_percentile=result.finish_percentile, teams_beaten=result.teams_beaten,
            rounds_played=result.rounds_counted, total_strokes=result.total_strokes, total_to_par=result.total_to_par,
            strokes_behind_winner=result.strokes_behind_winner,
            average_strokes_vs_field=sum(vs_field) / len(vs_field) if vs_field else None,
            rounds=[TimelineRound(**r.model_dump()) for r in result.rounds], review_status=review_status,
            review_note=review_note, data_quality=notes, warnings=list(result.warnings),
        )

    events = [event(r) for r in summary.tournaments]
    if order == "desc":
        events.reverse()
    chunk, pagination = page(events, limit, offset)
    seasons_out = [_period(label, team_summary(records, seasons=[label]), datasets)
                   for label in sorted({r.season for r in summary.tournaments})]
    timeline = TeamTimeline(events=chunk, seasons=seasons_out, overall=_period("all", summary, datasets),
                            methodology=TIMELINE_METHODOLOGY)
    return envelope(session, timeline, pagination=pagination, season=season, dataset=dataset, order=order)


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
    """UC Davis hole-level scoring by par type across players, optionally for one tournament or entry type."""
    rounds = _team_rounds(session, season, tournament_id, None, entry_type)
    return envelope(session, scoring_by_par_type(rounds), season=season, tournament_id=tournament_id, entry_type=entry_type)


@router.get("/team/segments", response_model=Envelope[SegmentAnalysis], tags=["team"])
def team_segments(session: SessionDep, season: Seasons, tournament_id: TournamentFilter = None,
                  player_id: PlayerFilter = None, entry_type: EntryType = None) -> Envelope:
    """UC Davis hole-level scoring by segment of the round (front and back nine, opening and closing holes)."""
    rounds = _team_rounds(session, season, tournament_id, player_id, entry_type)
    return envelope(session, segment_analysis(rounds), season=season, tournament_id=tournament_id, player_id=player_id,
                    entry_type=entry_type)


@router.get("/tournaments/{tournament_id}/team-results", response_model=Envelope[TeamTournamentResult], tags=["tournaments"])
def tournament_team_results(tournament_id: TournamentPath, session: SessionDep) -> Envelope:
    """The UC Davis team result in one hole-level tournament, with every team's result (team level)."""
    require_tournament(session, tournament_id)
    result = team_tournament_result(load_team_results(session, tournament_ids=[tournament_id]))
    if result is None:
        raise ApiError(404, "team_result_not_found", f"no UC Davis team result for tournament {tournament_id}")
    return envelope(session, result, tournament_id=tournament_id)


@router.get("/tournaments/{tournament_id}/segments", response_model=Envelope[SegmentAnalysis], tags=["tournaments"])
def tournament_segments(tournament_id: TournamentPath, session: SessionDep, player_id: PlayerFilter = None,
                        entry_type: EntryType = None) -> Envelope:
    """UC Davis scoring by segment of the round in one hole-level tournament."""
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
    """UC Davis scoring on each hole of one hole-level tournament, and the holes ranked by difficulty."""
    require_tournament(session, tournament_id)
    rounds = _team_rounds(session, None, tournament_id, player_id, entry_type)
    return envelope(session, _hole_report(rounds, min_scores), tournament_id=tournament_id, player_id=player_id,
                    entry_type=entry_type, min_scores=min_scores)


@router.get("/courses/{course_id}/holes", response_model=Envelope[HoleReport], tags=["courses"])
def course_holes(course_id: CoursePath, session: SessionDep, season: Seasons, player_id: PlayerFilter = None,
                 entry_type: EntryType = None, min_scores: MinScores = 5) -> Envelope:
    """UC Davis scoring on each hole of one course across tournaments, and the holes ranked by difficulty."""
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
def historical_events(session: SessionDep, season: Seasons, order: Order = "asc", limit: Limit = DEFAULT_LIMIT,
                      offset: Offset = 0) -> Envelope:
    """Events from the official result PDFs: round totals only, no hole data."""
    items = [HistoricalEventItem(**e) for e in list_historical_events(session, seasons=season)]
    if order == "desc":
        items.reverse()
    chunk, pagination = page(items, limit, offset)
    return envelope(session, chunk, pagination=pagination, season=season, order=order)


@router.get("/historical/events/{event_id}", response_model=Envelope[HistoricalEventDetail], tags=["historical"])
def historical_event(event_id: EventPath, session: SessionDep) -> Envelope:
    """Every team row (team level only), UC Davis player results, and UC Davis results whose identity is held."""
    event = get_historical_event(session, event_id)
    if event is None:
        raise ApiError(404, "historical_event_not_found", f"no historical event with id {event_id}")
    return envelope(session, HistoricalEventDetail(**event), event_id=event_id)


@router.get("/historical/players", response_model=Envelope[list[HistoricalPlayerItem]], tags=["historical"])
def historical_players(session: SessionDep, season: Seasons, limit: Limit = DEFAULT_LIMIT, offset: Offset = 0) -> Envelope:
    """Roster players with round-total results, each with a summary that treats every event as one independent unit.
    Results whose identity is held are never included."""
    by_player: dict[int, list[RoundTotalRecord]] = defaultdict(list)
    for record in load_round_total_records(session, seasons=season):
        by_player[record.player_id].append(record)
    items = [HistoricalPlayerItem(player_id=p["player_id"], name=p["name"], roster_seasons=p["roster_seasons"],
                                  events=p["historical_events"], rounds=p["historical_rounds"],
                                  summary=round_total_summary(by_player.get(p["player_id"], [])))
             for p in list_players(session, seasons=season) if p["historical_rounds"]]
    chunk, pagination = page(items, limit, offset)
    return envelope(session, chunk, pagination=pagination, season=season)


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
