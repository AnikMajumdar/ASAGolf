"""Response models for the API. Analytics results are returned as the engine's own models inside `Envelope`."""

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ..analytics import PlayerComparison
from ..analytics.player_trends import RoundConsistency
from ..analytics.statistics import Estimate

T = TypeVar("T")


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
    tournaments: int
    player_rounds: int
    team_results: int
    roster_players: int = Field(description="Players with a roster membership in the database for this season")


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
