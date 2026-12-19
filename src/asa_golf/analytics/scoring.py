"""Scoring by par type: average strokes, average score to par, and how often each score type occurs."""

from collections.abc import Hashable, Sequence
from typing import Literal

from .records import (
    SCORE_TYPES,
    ClusterLevel,
    HoleResult,
    PlayerRoundRecord,
    ScoreType,
    cluster_key,
    resolve_cluster_level,
)
from .statistics import Estimate, Proportion, Result, clustered_mean, clustered_proportion

STANDARD_PARS = (3, 4, 5)


class ParTypeScoring(Result):
    """Scoring on holes of one par value, or on all holes when `par` is None."""

    par: int | None
    n_holes: int
    n_rounds: int
    n_players: int
    cluster_level: ClusterLevel
    average_strokes: Estimate
    average_to_par: Estimate
    score_types: dict[ScoreType, Proportion]


class ScoringBreakdown(Result):
    n_rounds: int
    n_players: int
    n_holes: int
    incomplete_rounds: int
    cluster_level: ClusterLevel
    by_par: tuple[ParTypeScoring, ...]
    overall: ParTypeScoring

    def for_par(self, par: int) -> ParTypeScoring | None:
        return next((p for p in self.by_par if p.par == par), None)


def score_type_rates(observations: Sequence[tuple[Hashable, HoleResult]]) -> dict[ScoreType, Proportion]:
    """Rate of each score type among (cluster, hole) observations. Every type is present, even at zero."""
    return {kind: clustered_proportion((c, hole.score_type == kind) for c, hole in observations) for kind in SCORE_TYPES}


def _summarize(par: int | None, observations: Sequence[tuple[PlayerRoundRecord, HoleResult]],
               level: ClusterLevel) -> ParTypeScoring:
    tagged = [(cluster_key(r, level), h) for r, h in observations]
    return ParTypeScoring(
        par=par,
        n_holes=len(observations),
        n_rounds=len({r.round_key for r, _ in observations}),
        n_players=len({r.player_id for r, _ in observations}),
        cluster_level=level,
        average_strokes=clustered_mean((c, h.strokes) for c, h in tagged),
        average_to_par=clustered_mean((c, h.to_par) for c, h in tagged),
        score_types=score_type_rates(tagged),
    )


def scoring_by_par_type(
    rounds: Sequence[PlayerRoundRecord], *, cluster_by: ClusterLevel | Literal["auto"] = "auto"
) -> ScoringBreakdown:
    """Par 3, 4 and 5 scoring (plus any other par present) for the given rounds.

    Every recorded hole counts, including holes from incomplete rounds, because the hole is the unit being
    described. Intervals are clustered (by player when several players are present, otherwise by round), so
    holes from the same player or round are not treated as independent. Pars with no holes are still
    reported, with sample size 0 and status "no_data".
    """
    level = resolve_cluster_level(rounds, cluster_by)
    observations = [(r, h) for r in rounds for h in r.holes]
    pars = sorted(set(STANDARD_PARS) | {h.par for _, h in observations})
    return ScoringBreakdown(
        n_rounds=len(rounds),
        n_players=len({r.player_id for r in rounds}),
        n_holes=len(observations),
        incomplete_rounds=sum(not r.is_complete for r in rounds),
        cluster_level=level,
        by_par=tuple(_summarize(par, [(r, h) for r, h in observations if h.par == par], level) for par in pars),
        overall=_summarize(None, observations, level),
    )
