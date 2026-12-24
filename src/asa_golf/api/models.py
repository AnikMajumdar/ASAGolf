"""Response models for the API. Analytics results are returned as the engine's own models inside `Envelope`."""

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ..analytics import PlayerComparison, RoundTotalSummary
from ..analytics.player_trends import RoundConsistency
from ..analytics.statistics import Estimate
from ..data_quality import DataQualityNote

T = TypeVar("T")
DataGranularity = Literal["hole_level", "round_totals", "both", "none"]
Dataset = Literal["hole_level", "round_totals"]
RoundStatus = Literal["recorded", "missing", "withdrawn", "disqualified"]
EntryKind = Literal["team", "individual", "unknown"]


class Pagination(BaseModel):
    limit: int
    offset: int
    total: int = Field(description="Items matching the filters, before paging")
    returned: int


class Meta(BaseModel):
    filters: dict[str, Any] = Field(description="Filters applied to this response")
    data_version: datetime | None = Field(
        description="When the data last changed (the latest load that changed it; before load history, the latest "
                    "ingestion). Responses only change when this does")
    generated_at: datetime
    pagination: Pagination | None = Field(default=None, description="Paginated lists only")


class Envelope(BaseModel, Generic[T]):
    model_config = ConfigDict(frozen=True)

    data: T
    meta: Meta


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None
    request_id: str | None = Field(default=None, description="Also in the X-Request-ID header and the API's logs; "
                                                             "quote it when reporting a problem")


class ErrorResponse(BaseModel):
    error: ErrorDetail


DatabaseState = Literal["ok", "unavailable", "not_configured", "busy"]


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    database: DatabaseState
    api_version: str


class Probe(BaseModel):
    """Liveness (`ok`) or readiness (`ready`, `not_ready`). No token needed; no other detail is given."""

    status: Literal["ok", "ready", "not_ready"]


class Me(BaseModel):
    id: str = Field(description="The identity provider's user id (local-development in local mode)")
    auth_method: Literal["local", "oidc"]
    roles: list[str] = Field(description="Known roles from the verified token: admin, coach, analyst, athlete, member "
                                         "(every signed-in account when the API gives the default role)")
    permissions: list[str] = Field(description="What the roles allow now, e.g. read:team, read:players")
    athlete_access: Literal["enabled", "disabled"]
    player_id: int | None = Field(description="An athlete's own player record, from the verified token")


class PoolStatus(BaseModel):
    size: int = Field(description="Configured connections kept open")
    max_overflow: int
    timeout_seconds: float
    checked_out: int | None = Field(description="Connections in use now")
    idle: int | None = Field(description="Open connections waiting in the pool")
    overflow: int | None = Field(description="Connections beyond size in use now (negative while the pool fills)")


class RateLimitStatus(BaseModel):
    enabled: bool
    instances: int
    per_instance: dict[str, str] = Field(description="Each class's limit on this instance: requests/period:burst")
    tracked_buckets: int


class Runtime(BaseModel):
    api_version: str
    environment: Literal["local", "staging"]
    auth_mode: Literal["local", "oidc"]
    athlete_access: Literal["enabled", "disabled"]
    started_at: datetime
    uptime_seconds: float
    database_pool: PoolStatus | None = Field(description="None until the first request opens the pool")
    rate_limits: RateLimitStatus


class SeasonItem(BaseModel):
    label: str
    start_year: int
    tournaments: int = Field(description="Hole-level (Clippd) tournaments")
    player_rounds: int = Field(description="UC Davis hole-level rounds")
    team_results: int = Field(description="Team results in hole-level tournaments")
    roster_players: int = Field(description="Players with a roster membership in the database for this season")
    historical_events: int = Field(description="Round-total events from official result PDFs (/historical/events)")
    historical_team_results: int = Field(description="Team rows in those events (every school, team level only)")
    historical_player_rounds: int = Field(description="Recorded round totals of roster players; held identities excluded")
    data_granularity: DataGranularity = Field(
        description="hole_level: hole-by-hole data; round_totals: round totals only; both; or none")


class CourseRoundItem(BaseModel):
    round_number: int
    course_id: str
    course_name: str
    par: int
    yards: int
    status: Literal["ACTIVE", "CANCELLED"]


class TournamentItem(BaseModel):
    tournament_id: str = Field(description="Clippd tournament id (natural key)")
    name: str
    season: str
    start_date: date
    end_date: date
    venue: str
    is_complete: bool | None
    rounds: list[CourseRoundItem]
    uc_davis_player_rounds: int
    team_results: int
    uc_davis_finish: str | None = Field(default=None, description="UC Davis finish, e.g. T11, when team results exist")
    data_quality: list[DataQualityNote] = Field(default_factory=list,
                                                description="Documented, unresolved discrepancies in this tournament's data")


class PlayerItem(BaseModel):
    player_id: int
    name: str
    roster_seasons: list[str]
    rounds: int = Field(description="Hole-level rounds stored for the player (within the season filter)")
    historical_events: int = Field(description="Round-total events with a result for the player (within the season filter)")
    historical_rounds: int = Field(description="Recorded round totals for the player (within the season filter)")


class PlayerList(BaseModel):
    players: list[PlayerItem]
    comparison: PlayerComparison


class PlayerSummaryOut(BaseModel):
    player_id: int
    name: str
    roster_seasons: list[str]
    seasons_with_rounds: list[str]
    n_rounds: int
    n_tournaments: int
    scoring_average: Estimate
    average_to_par: Estimate
    average_strokes_vs_field: Estimate
    consistency: RoundConsistency
    warnings: list[str]
    historical_events: int = Field(description="Round-total events in /historical/players/{player_id} (season filter applied)")
    historical_rounds: int = Field(description="Recorded round totals in those events; not part of the statistics above")


class HistoricalRound(BaseModel):
    round_number: int
    strokes: int | None = Field(description="As printed; null when the round has no score")
    status: RoundStatus


class HistoricalEventItem(BaseModel):
    event_id: str = Field(description="Event slug (natural key), e.g. 2022-10-21-stanford-intercollegiate")
    season: str
    name: str = Field(description="As on the official schedule")
    start_date: date
    end_date: date
    venue: str | None = Field(description="Location on the official schedule")
    course: str | None = Field(description="Course printed in the PDF")
    rounds: int
    par_per_round: int | None
    par_source: Literal["printed", "derived"] | None = Field(
        description="printed in the PDF, or derived consistently from every row's score to par")
    review_status: Literal["validated", "reviewed"] = Field(
        description="validated by every check, or loaded under the review decisions in review_note")
    review_note: str | None
    source_url: str = Field(description="The official result PDF")
    field_size: int = Field(description="Team rows in the PDF")
    uc_davis_finish: str | None = Field(description="e.g. T6")
    uc_davis_round_strokes: list[int | None]
    uc_davis_total_strokes: int | None = Field(description="As printed; null when the PDF prints no total")
    uc_davis_total_to_par: int | None
    uc_davis_player_count: int = Field(description="UC Davis results of roster players")
    unresolved_entry_count: int = Field(description="UC Davis results whose identity is held")
    data_granularity: Literal["round_totals"] = "round_totals"


class HistoricalTeamRow(BaseModel):
    """One school's team row, as printed. No player of another school is stored or returned."""

    listing_order: int = Field(description="Row in the PDF's team table; tells apart teams printed with the same name")
    school_name: str = Field(description="As printed")
    is_uc_davis: bool
    clippd_school_id: str | None = Field(description="Only when the printed name matches one Clippd team unambiguously")
    position: int | None
    is_tied: bool
    finish_label: str | None
    rounds: list[HistoricalRound]
    total_strokes: int | None = Field(description="As printed")
    total_to_par: int | None = Field(description="As printed")
    rounds_sum: int | None = Field(description="Derived: the sum of the printed rounds")
    total_minus_rounds: int | None = Field(
        description="Derived: printed total minus the sum of the rounds; non-zero only for a source discrepancy")
    review_status: Literal["validated", "source_discrepancy"]
    review_note: str | None


class HistoricalPlayerEntry(BaseModel):
    player_id: int
    player_name: str
    name_as_printed: str
    identity_basis: Literal["roster_name", "alias"]
    entry_type: EntryKind
    position_text: str | None
    position: int | None
    is_tied: bool | None
    rounds: list[HistoricalRound]
    total_strokes: int | None
    total_to_par: int | None


class UnresolvedEntry(BaseModel):
    """A UC Davis result printed for someone whose identity is held. It is never a player and never in statistics."""

    name_as_printed: str
    identity_status: Literal["held"]
    entry_type: EntryKind
    position_text: str | None
    position: int | None
    is_tied: bool | None
    rounds: list[HistoricalRound]
    total_strokes: int | None
    total_to_par: int | None
    hold_reason: str


class HistoricalEventDetail(HistoricalEventItem):
    teams: list[HistoricalTeamRow]
    players: list[HistoricalPlayerEntry]
    unresolved_entries: list[UnresolvedEntry]


class HistoricalPlayerEvent(BaseModel):
    event_id: str
    event_name: str
    season: str
    start_date: date
    end_date: date
    name_as_printed: str
    identity_basis: Literal["roster_name", "alias"]
    entry_type: EntryKind
    position_text: str | None
    position: int | None
    is_tied: bool | None
    rounds: list[HistoricalRound]
    total_strokes: int | None
    total_to_par: int | None
    par_per_round: int | None
    par_source: Literal["printed", "derived"] | None


class HistoricalPlayerOut(BaseModel):
    player_id: int
    name: str
    roster_seasons: list[str]
    events: list[HistoricalPlayerEvent]
    summary: RoundTotalSummary
    data_granularity: Literal["round_totals"] = "round_totals"


# --- Dataset status ----------------------------------------------------------------------------------------------

class LoadItem(BaseModel):
    """One loader run. Error text and source details are kept for operators and never served."""

    load_id: int
    loader: Literal["clippd", "clippd_backfill", "historical"]
    status: Literal["running", "succeeded", "partial", "failed"] = Field(
        description="partial: finished, but some sources were not loaded (for example pending review); "
                    "running: in progress, or interrupted")
    started_at: datetime
    finished_at: datetime | None
    changed: bool = Field(description="The data differs from the previous recorded version; identical reloads are false")
    sources_total: int
    sources_loaded: int


class SeasonCoverage(BaseModel):
    label: str
    data_granularity: DataGranularity
    in_database: bool = Field(description="False for a season with no stored rows at all")


class Coverage(BaseModel):
    first_season_with_data: str | None
    latest_season_with_data: str | None
    current_season: str = Field(description="The season today falls in (seasons run August to July)")
    seasons: list[SeasonCoverage] = Field(description="Every season from the first with data to the current one")
    missing_seasons: list[str] = Field(description="Seasons in that range with no tournament data")


class DatasetStatus(BaseModel):
    data_version: datetime | None = Field(description="The same value as meta.data_version")
    version_basis: Literal["load_history", "source_documents", "none"] = Field(
        description="load_history: the latest recorded load that changed data; source_documents: the latest "
                    "ingestion, for data loaded before load history existed or when it cannot be read")
    load_history_available: bool
    dataset_fingerprint: str | None = Field(description="sha256 of the data content after the latest successful load")
    last_change: LoadItem | None
    last_successful_load: LoadItem | None
    recent_loads: list[LoadItem] = Field(description="Newest first")
    coverage: Coverage


# --- Team timeline (both datasets, team level) -------------------------------------------------------------------

class TimelineRound(BaseModel):
    round_number: int
    strokes: int | None
    to_par: int | None = Field(description="Hole-level events only; the official PDFs give no par for team rounds")
    n_teams: int = Field(description="Teams with a score for this round, including UC Davis")
    field_average: float | None = Field(description="Mean strokes of the other teams in this round (team totals)")
    strokes_vs_field: float | None = Field(description="UC Davis strokes minus field_average; negative is better")
    round_rank: int | None


class TimelineEvent(BaseModel):
    event_id: str = Field(description="Clippd tournament id (hole_level) or historical event id (round_totals)")
    dataset: Dataset
    detail_path: str = Field(description="The API path with this event's detail")
    name: str
    season: str
    start_date: date
    end_date: date
    venue: str | None
    field_size: int = Field(description="Teams in the results")
    position: int | None
    is_tied: bool
    finish_label: str | None
    finish_percentile: float | None = Field(description="1 = won, 0 = last: (field size - position) / (field size - 1)")
    teams_beaten: int | None
    rounds_played: int
    total_strokes: int | None = Field(description="As stored; official PDFs: as printed")
    total_to_par: int | None
    strokes_behind_winner: int | None
    average_strokes_vs_field: float | None = Field(description="Mean of the rounds' strokes_vs_field (team level)")
    rounds: list[TimelineRound]
    review_status: Literal["validated", "reviewed"] | None = Field(description="Historical events only")
    review_note: str | None
    data_quality: list[DataQualityNote]
    warnings: list[str]


class TeamPeriodSummary(BaseModel):
    period: str = Field(description="A season label, or 'all' for every event in the response")
    datasets: list[Dataset]
    n_events: int
    wins: int
    top_three: int
    best_finish: str | None
    average_finish_percentile: Estimate = Field(description="Events are the independent units")
    average_round_vs_field: Estimate = Field(description="Team strokes per round minus the other teams' mean")
    average_round_to_par: Estimate = Field(description="Hole-level events only")


class TeamTimeline(BaseModel):
    events: list[TimelineEvent]
    seasons: list[TeamPeriodSummary] = Field(description="One per season with events (all filtered events, not paged)")
    overall: TeamPeriodSummary
    methodology: list[str]


# --- Historical players -------------------------------------------------------------------------------------------

class HistoricalPlayerItem(BaseModel):
    player_id: int
    name: str
    roster_seasons: list[str]
    events: int = Field(description="Events with a recorded round (season filter applied)")
    rounds: int = Field(description="Recorded round totals (season filter applied)")
    summary: RoundTotalSummary
    data_granularity: Literal["round_totals"] = "round_totals"
