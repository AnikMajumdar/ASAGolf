"""Performance over the first three, middle twelve and final three holes played.

Holes are taken in the order they were played, starting from the round's actual starting hole and wrapping
from 18 to 1, so shotgun starts are handled. Rounds whose starting hole is unknown, or that are incomplete,
are left out and counted by reason; hole 1 is never assumed to be the first hole played.
"""

from collections import Counter
from collections.abc import Sequence
from typing import Literal

from .records import ClusterLevel, HoleResult, PlayerRoundRecord, cluster_key, resolve_cluster_level
from .statistics import Coefficient, Estimate, PairedComparison, Result, absorbed_slope, clustered_mean, paired_comparison

SegmentName = Literal["first_three", "middle_twelve", "final_three"]
SEGMENTS: tuple[tuple[SegmentName, slice], ...] = (
    ("first_three", slice(0, 3)),
    ("middle_twelve", slice(3, 15)),
    ("final_three", slice(15, 18)),
)
UNKNOWN_START = "starting hole unknown"
INCOMPLETE = "incomplete round"


class SegmentStats(Result):
    segment: SegmentName
    holes_per_round: int
    n_rounds: int
    n_holes: int
    average_to_par_per_hole: Estimate
    average_strokes_per_hole: Estimate
    average_par_per_hole: float | None  # the par mix of a segment depends on where the round started


class SegmentAnalysis(Result):
    cluster_level: ClusterLevel
    n_rounds_used: int
    n_players: int
    excluded_rounds: dict[str, int]
    starting_holes: dict[int, int]
    segments: tuple[SegmentStats, ...]
    finish_minus_start: PairedComparison  # raw: includes any difference in difficulty between the holes involved
    start_minus_middle: PairedComparison
    finish_minus_middle: PairedComparison
    finish_minus_start_within_hole: Coefficient  # same hole played last vs first, net of hole and player effects
    holes_played_first_and_last: int  # holes that were among the first three in some rounds and the final three in others
    scores_on_those_holes: int  # the scores that carry the within-hole comparison

    def segment(self, name: SegmentName) -> SegmentStats:
        return next(s for s in self.segments if s.segment == name)


def _average(holes: Sequence[HoleResult], attribute: str) -> float:
    return sum(getattr(h, attribute) for h in holes) / len(holes)


def segment_analysis(
    rounds: Sequence[PlayerRoundRecord], *, cluster_by: ClusterLevel | Literal["auto"] = "auto"
) -> SegmentAnalysis:
    """Segment averages (per hole, relative to par) and paired comparisons between segments.

    Each usable round contributes one value per segment, so segments are compared within the same round.
    Differences are positive when the later segment is played worse (more strokes over par per hole).

    The raw comparisons also contain the difference in difficulty between the holes in each segment: when
    every round starts on hole 1, "first three" always means holes 1-3 and "final three" holes 16-18.
    `finish_minus_start_within_hole` compares the same hole played among the final three against the same
    hole played among the first three, after removing hole and player effects. It is only identified by
    holes that were played in both positions, which needs varied starting holes such as shotgun starts.
    """
    excluded: Counter[str] = Counter()
    used: list[tuple[PlayerRoundRecord, dict[SegmentName, tuple[HoleResult, ...]]]] = []
    for r in rounds:
        order = r.holes_in_play_order()
        if order is None:
            excluded[INCOMPLETE if not r.is_complete else UNKNOWN_START] += 1
            continue
        used.append((r, {name: order[part] for name, part in SEGMENTS}))

    level = resolve_cluster_level([r for r, _ in used], cluster_by)
    segments = []
    for name, part in SEGMENTS:
        size = len(range(18)[part])
        segments.append(SegmentStats(
            segment=name,
            holes_per_round=size,
            n_rounds=len(used),
            n_holes=size * len(used),
            average_to_par_per_hole=clustered_mean((cluster_key(r, level), _average(s[name], "to_par")) for r, s in used),
            average_strokes_per_hole=clustered_mean((cluster_key(r, level), _average(s[name], "strokes")) for r, s in used),
            average_par_per_hole=(sum(_average(s[name], "par") for _, s in used) / len(used)) if used else None,
        ))

    def compare(later: SegmentName, earlier: SegmentName, description: str) -> PairedComparison:
        return paired_comparison(description, (
            (cluster_key(r, level), _average(s[later], "to_par") - _average(s[earlier], "to_par")) for r, s in used
        ))

    within_hole_rows = []
    positions: dict[tuple, set[int]] = {}
    ends: tuple[tuple[int, SegmentName], ...] = ((0, "first_three"), (1, "final_three"))
    for r, s in used:
        for x, segment in ends:
            for h in s[segment]:
                hole = (r.tournament_id, r.course_id, h.hole_number, h.par)
                positions.setdefault(hole, set()).add(x)
                within_hole_rows.append((cluster_key(r, level), (hole, r.player_id), x, h.to_par))

    return SegmentAnalysis(
        cluster_level=level,
        n_rounds_used=len(used),
        n_players=len({r.player_id for r, _ in used}),
        excluded_rounds=dict(excluded),
        starting_holes=dict(sorted(Counter(r.starting_hole for r, _ in used if r.starting_hole is not None).items())),
        segments=tuple(segments),
        finish_minus_start=compare("final_three", "first_three",
                                   "final three minus first three holes, to par per hole (raw: includes hole difficulty)"),
        start_minus_middle=compare("first_three", "middle_twelve", "first three minus middle twelve holes, to par per hole"),
        finish_minus_middle=compare("final_three", "middle_twelve", "final three minus middle twelve holes, to par per hole"),
        finish_minus_start_within_hole=absorbed_slope(within_hole_rows),
        holes_played_first_and_last=sum(len(x) == 2 for x in positions.values()),
        scores_on_those_holes=sum(len(positions[row[1][0]]) == 2 for row in within_hole_rows),
    )
