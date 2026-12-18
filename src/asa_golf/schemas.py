from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

HOLES = 18
MIN_STROKES = 1
MAX_STROKES = 20


class CourseRound(BaseModel):
    round_number: int = Field(ge=1)
    course_id: str
    course_name: str
    pars: list[int]
    yards: list[int]
    total_par: int
    total_yards: int
    status: Literal["ACTIVE", "CANCELLED"] = "ACTIVE"

    @model_validator(mode="after")
    def check_totals(self) -> "CourseRound":
        if len(self.pars) != HOLES or len(self.yards) != HOLES:
            raise ValueError(f"round {self.round_number} must have {HOLES} holes")
        if sum(self.pars) != self.total_par:
            raise ValueError(f"round {self.round_number} hole pars do not sum to total_par")
        if sum(self.yards) != self.total_yards:
            raise ValueError(f"round {self.round_number} hole yards do not sum to total_yards")
        return self


class PlayerRound(BaseModel):
    round_number: int = Field(ge=1)
    strokes: list[int]
    total_strokes: int
    starting_hole: int | None = Field(default=None, ge=1, le=HOLES)

    @model_validator(mode="after")
    def check_strokes(self) -> "PlayerRound":
        if len(self.strokes) != HOLES:
            raise ValueError(f"round {self.round_number} must have {HOLES} hole scores")
        if any(not MIN_STROKES <= s <= MAX_STROKES for s in self.strokes):
            raise ValueError(f"round {self.round_number} has a hole score outside {MIN_STROKES}-{MAX_STROKES}")
        if sum(self.strokes) != self.total_strokes:
            raise ValueError(f"round {self.round_number} hole strokes do not sum to total_strokes")
        return self


class PlayerResult(BaseModel):
    clippd_player_id: str
    player_name: str
    school_name: str
    entry_type: Literal["team", "individual"]
    team_label: str | None = None
    rounds: list[PlayerRound] = Field(min_length=1)
    total_strokes: int

    @model_validator(mode="after")
    def check_total(self) -> "PlayerResult":
        if sum(r.total_strokes for r in self.rounds) != self.total_strokes:
            raise ValueError(f"{self.player_name}: round totals do not sum to total_strokes")
        return self


class ExcludedEntry(BaseModel):
    player_name: str
    school_name: str
    reason: str


class TournamentData(BaseModel):
    clippd_tournament_id: str
    name: str
    gender: str
    start_date: date
    end_date: date
    venue: str
    is_complete: bool | None = None
    team_counting_scores: int | None = Field(default=None, ge=1)
    courses: list[CourseRound]
    players: list[PlayerResult]
    excluded: list[ExcludedEntry] = []


class TeamRound(BaseModel):
    round_number: int = Field(ge=1)
    strokes: int = Field(gt=0)
    to_par: int


class TeamResult(BaseModel):
    """One team entry on a tournament's team leaderboard. Holds no player-level data."""

    clippd_school_id: str
    school_name: str
    team_label: str
    position: int | None = Field(default=None, ge=1)
    is_tied: bool
    rounds: list[TeamRound]
    total_strokes: int | None
    total_to_par: int | None

    @model_validator(mode="after")
    def check_totals(self) -> "TeamResult":
        if self.total_strokes is not None and sum(r.strokes for r in self.rounds) != self.total_strokes:
            raise ValueError(f"{self.school_name}: team round strokes do not sum to total_strokes")
        if self.total_to_par is not None and sum(r.to_par for r in self.rounds) != self.total_to_par:
            raise ValueError(f"{self.school_name}: team round to-par values do not sum to total_to_par")
        return self


class TeamLeaderboard(BaseModel):
    clippd_tournament_id: str
    counting_scores: int = Field(ge=1)
    teams: list[TeamResult] = Field(min_length=1)


class RosterPlayer(BaseModel):
    full_name: str  # canonical name, as stored in the player table
    official_name: str | None = None  # as printed on the official roster, when it differs from full_name
    profile_url: str | None = None  # the player's page for this season on the official site
    clippd_names: list[str] = []  # source spellings; filled from the alias registry when the roster is loaded


class RosterFile(BaseModel):
    season: str
    source_url: str
    retrieved_on: date | None = None
    players: list[RosterPlayer]

    @model_validator(mode="after")
    def check_unique_players(self) -> "RosterFile":
        names = [p.full_name for p in self.players]
        if len(names) != len(set(names)):
            raise ValueError(f"{self.season} roster lists a player more than once")
        return self


class PlayerAliases(BaseModel):
    canonical_name: str
    aliases: list[str] = Field(min_length=1)
    clippd_player_id: str | None = None
    note: str | None = None


class AliasRegistry(BaseModel):
    """Source spellings for each canonical player, kept in one file for every season."""

    description: str | None = None
    players: list[PlayerAliases]

    @model_validator(mode="after")
    def check_unambiguous(self) -> "AliasRegistry":
        canonical = [p.canonical_name for p in self.players]
        if len(canonical) != len(set(canonical)):
            raise ValueError("a canonical name appears more than once in the alias registry")
        seen: dict[str, str] = {}
        for p in self.players:
            for alias in p.aliases:
                if alias in canonical:
                    raise ValueError(f"alias {alias!r} is also a canonical name")
                if seen.setdefault(alias, p.canonical_name) != p.canonical_name:
                    raise ValueError(f"alias {alias!r} points to more than one player")
        return self

    def canonical(self, name: str) -> str:
        """The canonical name for a source spelling (the name itself when it is not an alias)."""
        return next((p.canonical_name for p in self.players if name in p.aliases), name)

    def aliases_for(self, canonical_name: str) -> list[str]:
        return next((list(p.aliases) for p in self.players if p.canonical_name == canonical_name), [])
