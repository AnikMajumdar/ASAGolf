"""Hole-by-hole performance, compared relative to par.

A hole is identified by course, hole number and par, so the same hole number on different courses, or a hole
whose par changed between set-ups, is never pooled. Holes are ranked by average score to par, never by raw
strokes, and each hole is also compared with the other holes of the same par in its group.
"""

from collections import defaultdict
from collections.abc import Sequence
from typing import Literal

from .records import ClusterLevel, HoleResult, PlayerRoundRecord, ScoreType, cluster_key, resolve_cluster_level
from .scoring import score_type_rates
from .statistics import Estimate, Proportion, Result, clustered_mean, sample_sd

GroupBy = Literal["course", "tournament"]
DEFAULT_MIN_SCORES = 5


class HoleStats(Result):
    course_id: str
    course_name: str
    tournament_id: str | None  # set only when grouping by tournament
    tournament_name: str | None
    hole_number: int
    par: int
    yards_min: int | None
    yards_max: int | None
    n_scores: int
    n_players: int
    cluster_level: ClusterLevel
    average_strokes: float | None
    average_to_par: Estimate
    to_par_sd: float | None  # consistency: spread of scores to par on this hole
    vs_par_type_average: float | None  # this hole's average to par minus that of all same-par holes in the group
    score_types: dict[ScoreType, Proportion]


class HoleRanking(Result):
    course_id: str
    course_name: str
    tournament_id: str | None
    min_scores: int
    best: tuple[HoleStats, ...]
    worst: tuple[HoleStats, ...]
    not_ranked: tuple[int, ...]  # hole numbers with fewer than min_scores scores


def hole_stats(
    rounds: Sequence[PlayerRoundRecord],
    *,
    group_by: GroupBy = "course",
    cluster_by: ClusterLevel | Literal["auto"] = "auto",
) -> list[HoleStats]:
    """Statistics for every hole played, grouped by course (default) or by tournament and course."""
    level = resolve_cluster_level(rounds, cluster_by)
    groups: dict[tuple, list[tuple[PlayerRoundRecord, HoleResult]]] = defaultdict(list)
    for r in rounds:
        tournament = r.tournament_id if group_by == "tournament" else None
        for h in r.holes:
            groups[(r.course_id, tournament, h.hole_number, h.par)].append((r, h))

    par_type_means: dict[tuple, float] = {}
    by_par: dict[tuple, list[int]] = defaultdict(list)
    for (course, tournament, _, par), obs in groups.items():
        by_par[(course, tournament, par)].extend(h.to_par for _, h in obs)
    for key, values in by_par.items():
        par_type_means[key] = sum(values) / len(values)

    stats = []
    for (course, tournament, number, par), obs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or "", kv[0][2], kv[0][3])):
        first = obs[0][0]
        yards = [h.yards for _, h in obs if h.yards is not None]
        to_par = [h.to_par for _, h in obs]
        average_to_par = clustered_mean((cluster_key(r, level), h.to_par) for r, h in obs)
        stats.append(HoleStats(
            course_id=course,
            course_name=first.course_name,
            tournament_id=tournament,
            tournament_name=first.tournament_name if tournament else None,
            hole_number=number,
            par=par,
            yards_min=min(yards) if yards else None,
            yards_max=max(yards) if yards else None,
            n_scores=len(obs),
            n_players=len({r.player_id for r, _ in obs}),
            cluster_level=level,
            average_strokes=sum(h.strokes for _, h in obs) / len(obs),
            average_to_par=average_to_par,
            to_par_sd=sample_sd(to_par),
            vs_par_type_average=(average_to_par.mean - par_type_means[(course, tournament, par)]
                                 if average_to_par.mean is not None else None),
            score_types=score_type_rates([(cluster_key(r, level), h) for r, h in obs]),
        ))
    return stats


def rank_holes(stats: Sequence[HoleStats], *, min_scores: int = DEFAULT_MIN_SCORES, count: int = 3) -> list[HoleRanking]:
    """Best and worst holes of each course (or course and tournament) by average score to par.

    Holes with fewer than `min_scores` scores are not ranked. Ties are broken by the comparison with same-par
    holes, then by hole number. A hole never appears in both lists.
    """
    groups: dict[tuple, list[HoleStats]] = defaultdict(list)
    for s in stats:
        groups[(s.course_id, s.tournament_id)].append(s)
    rankings = []
    for (course, tournament), holes in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
        eligible = [h for h in holes if h.n_scores >= min_scores]
        ordered = sorted(eligible, key=lambda h: (h.average_to_par.mean, h.vs_par_type_average, h.hole_number))
        best = tuple(ordered[:count])
        worst = tuple(h for h in reversed(ordered) if h not in best)[:count]
        rankings.append(HoleRanking(
            course_id=course,
            course_name=holes[0].course_name,
            tournament_id=tournament,
            min_scores=min_scores,
            best=best,
            worst=worst,
            not_ranked=tuple(sorted(h.hole_number for h in holes if h.n_scores < min_scores)),
        ))
    return rankings
