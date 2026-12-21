"""Input records for the analytics engine.

The engine only works on these plain records and never reads the database. `asa_golf.queries` builds them
from stored data, and unit tests build synthetic ones.
"""

from collections.abc import Hashable, Iterable, Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HOLES_PER_ROUND = 18
UC_DAVIS_SCHOOL_ID = "3540"  # Clippd school id of the UC Davis women's team

ScoreType = Literal["eagle_or_better", "birdie", "par", "bogey", "double_bogey_or_worse"]
SCORE_TYPES: tuple[ScoreType, ...] = ("eagle_or_better", "birdie", "par", "bogey", "double_bogey_or_worse")
EntryType = Literal["team", "individual"]
ClusterLevel = Literal["player", "round", "tournament"]


def score_type(to_par: int) -> ScoreType:
    """Classify a hole score by strokes relative to par."""
    if to_par <= -2:
        return "eagle_or_better"
    if to_par == -1:
        return "birdie"
    if to_par == 0:
        return "par"
    if to_par == 1:
        return "bogey"
    return "double_bogey_or_worse"


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class HoleResult(Record):
    hole_number: int = Field(ge=1, le=HOLES_PER_ROUND)
    par: int = Field(ge=3, le=6)
    strokes: int = Field(ge=1, le=20)
    yards: int | None = Field(default=None, ge=1)

    @property
    def to_par(self) -> int:
        return self.strokes - self.par

    @property
    def score_type(self) -> ScoreType:
        return score_type(self.to_par)


class PlayerRoundRecord(Record):
    """One UC Davis player's round with the hole scores that were recorded."""

    player_id: int
    player_name: str
    season: str
    tournament_id: str
    tournament_name: str
    tournament_start: date
    round_number: int = Field(ge=1)
    course_id: str
    course_name: str
    entry_type: EntryType
    team_label: str | None = None
    starting_hole: int | None = Field(default=None, ge=1, le=HOLES_PER_ROUND)
    holes: tuple[HoleResult, ...]

    @model_validator(mode="after")
    def _one_score_per_hole(self) -> "PlayerRoundRecord":
        numbers = [h.hole_number for h in self.holes]
        if len(numbers) != len(set(numbers)):
            raise ValueError(f"{self.player_name} round {self.round_number}: a hole is scored more than once")
        return self

    @property
    def is_complete(self) -> bool:
        return len(self.holes) == HOLES_PER_ROUND

    @property
    def strokes(self) -> int:
        return sum(h.strokes for h in self.holes)

    @property
    def par(self) -> int:
        return sum(h.par for h in self.holes)

    @property
    def to_par(self) -> int:
        return self.strokes - self.par

    @property
    def round_key(self) -> tuple[str, int, int]:
        return (self.tournament_id, self.round_number, self.player_id)

    @property
    def chronological_key(self) -> tuple[date, str, int]:
        return (self.tournament_start, self.tournament_id, self.round_number)

    def holes_in_play_order(self) -> tuple[HoleResult, ...] | None:
        """The holes in the order they were played, or None when that order is unknown.

        Play starts at `starting_hole` and continues in ascending hole order, wrapping from 18 to 1. A shotgun
        start on hole 16 is therefore played 16, 17, 18, 1, ..., 15. The order is unknown when the starting
        hole is missing or the round is incomplete; hole 1 is never assumed.
        """
        if self.starting_hole is None or not self.is_complete:
            return None
        by_number = {h.hole_number: h for h in self.holes}
        return tuple(by_number[(self.starting_hole - 1 + i) % HOLES_PER_ROUND + 1] for i in range(HOLES_PER_ROUND))


class TeamRoundRecord(Record):
    round_number: int = Field(ge=1)
    strokes: int = Field(gt=0)
    to_par: int | None = None  # None when the source gives no par for the team's counting scores


class TeamResultRecord(Record):
    """One team entry in one tournament. Team level only: it has no player fields."""

    tournament_id: str
    tournament_name: str
    season: str
    tournament_start: date
    counting_scores: int | None = Field(default=None, ge=1)
    school_id: str
    school_name: str
    team_label: str
    position: int | None = Field(default=None, ge=1)
    is_tied: bool = False
    rounds: tuple[TeamRoundRecord, ...] = ()
    total_strokes: int | None = None
    total_to_par: int | None = None

    def round_result(self, round_number: int) -> TeamRoundRecord | None:
        return next((r for r in self.rounds if r.round_number == round_number), None)


def resolve_cluster_level(rounds: Sequence[PlayerRoundRecord], level: ClusterLevel | Literal["auto"]) -> ClusterLevel:
    """Choose the independent unit for intervals. "auto" uses players when there are several, otherwise rounds."""
    if level != "auto":
        return level
    return "player" if len({r.player_id for r in rounds}) > 1 else "round"


def cluster_key(round_: PlayerRoundRecord, level: ClusterLevel) -> Hashable:
    if level == "player":
        return round_.player_id
    if level == "tournament":
        return round_.tournament_id
    return round_.round_key


def filter_rounds(
    rounds: Iterable[PlayerRoundRecord],
    *,
    seasons: Iterable[str] | None = None,
    player_ids: Iterable[int] | None = None,
    tournament_ids: Iterable[str] | None = None,
    entry_types: Iterable[EntryType] | None = None,
) -> list[PlayerRoundRecord]:
    """Rounds matching every filter that is given. A filter left as None does not restrict."""
    wanted = [
        (set(seasons) if seasons is not None else None, "season"),
        (set(player_ids) if player_ids is not None else None, "player_id"),
        (set(tournament_ids) if tournament_ids is not None else None, "tournament_id"),
        (set(entry_types) if entry_types is not None else None, "entry_type"),
    ]
    return [r for r in rounds if all(values is None or getattr(r, field) in values for values, field in wanted)]
