"""Response models for the API. Analytics results are returned as the engine's own models inside `Envelope`."""

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ..analytics import PlayerComparison, RoundTotalSummary
from ..analytics.player_trends import RoundConsistency
from ..analytics.statistics import Estimate

T = TypeVar("T")
DataGranularity = Literal["hole_level", "round_totals", "both", "none"]
RoundStatus = Literal["recorded", "missing", "withdrawn", "disqualified"]
EntryKind = Literal["team", "individual", "unknown"]


class Meta(BaseModel):
    filters: dict[str, Any] = Field(description="Filters applied to this response")
    data_version: datetime | None = Field(description="When data was last ingested; responses only change when this does")
    generated_at: datetime


class Envelope(BaseModel, Generic[T]):
    model_config = ConfigDict(frozen=True)

    data: T
    meta: Meta


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable", "not_configured"]
    api_version: str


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
