"""Round-total analytics for the 2021-22 and 2022-23 official results, which give round totals but no hole scores.

Records here carry no holes, so the hole-level functions (par types, segments, holes) cannot receive them. A
player's rounds in one event share the course and the conditions, so the event is the independent unit: an
interval needs at least three events (`clustered_mean` withholds it otherwise).
"""

from collections.abc import Sequence
from datetime import date

from pydantic import Field

from .records import Record
from .statistics import Estimate, Result, clustered_mean


class RoundTotalRecord(Record):
    """One recorded round total of a UC Davis roster player, from an official result PDF."""

    player_id: int
    player_name: str
    season: str
    event_id: str  # the event's slug, e.g. 2022-10-21-stanford-intercollegiate
    event_name: str
    event_start: date
    round_number: int = Field(ge=1)
    strokes: int = Field(ge=55, le=120)
    par: int | None = Field(default=None, ge=60, le=80)  # par per round; None when the PDF gives no usable par

    @property
    def to_par(self) -> int | None:
        return self.strokes - self.par if self.par is not None else None


class RoundTotalSummary(Result):
    n_events: int
    n_rounds: int
    n_rounds_with_par: int
    scoring_average: Estimate  # strokes per round, clustered by event
    average_to_par: Estimate  # rounds whose event has a par only
    warnings: tuple[str, ...] = ()


def round_total_summary(records: Sequence[RoundTotalRecord]) -> RoundTotalSummary:
    """Scoring average and average to par of round totals, with each event as one independent cluster."""
    with_par = [r for r in records if r.to_par is not None]
    warnings = ["round totals only: hole-level statistics (par types, holes, segments) do not exist for these rounds"]
    if len(with_par) < len(records):
        warnings.append(f"{len(records) - len(with_par)} rounds come from events without a usable par and are left out "
                        "of the average to par")
    return RoundTotalSummary(
        n_events=len({r.event_id for r in records}),
        n_rounds=len(records),
        n_rounds_with_par=len(with_par),
        scoring_average=clustered_mean((r.event_id, r.strokes) for r in records),
        average_to_par=clustered_mean((r.event_id, r.to_par) for r in with_par if r.to_par is not None),
        warnings=tuple(warnings) if records else (),
    )
