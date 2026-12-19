"""Individual trends for UC Davis players: rounds over time, tournament comparisons and consistency.

Records reach the engine only from the UC Davis roster (see `asa_golf.queries`), so every player here is a
UC Davis women's golfer. Round-level metrics use complete 18-hole rounds only.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Literal

from .records import PlayerRoundRecord, filter_rounds
from .scoring import ScoringBreakdown, scoring_by_par_type
from .statistics import (
    Difference,
    Estimate,
    Result,
    SpreadEstimate,
    Trend,
    clustered_mean,
    intraclass_correlation,
    linear_trend,
    mean_difference,
    sd_with_interval,
)

FieldAverages = Mapping[tuple[str, int], float]  # (tournament id, round number) -> field average per counting score
FieldBasis = Literal["team_score_proxy"]  # a true field scoring average would need tournament-level data
FIELD_BASIS_NOTES: dict[str, str] = {
    "team_score_proxy": ("vs field is a team-score proxy, not a true field scoring average: each round is compared with "
                         "the other schools' team strokes per counting score, and only each team's best scores count, "
                         "so the baseline is biased low"),
}


class RoundPoint(Result):
    tournament_id: str
    tournament_name: str
    season: str
    tournament_start: date
    round_number: int
    course_id: str
    course_name: str
    entry_type: str
    strokes: int
    par: int
    to_par: int
    field_average: float | None
    strokes_vs_field: float | None


class TournamentComparison(Result):
    tournament_id: str
    tournament_name: str
    season: str
    tournament_start: date
    course_names: tuple[str, ...]
    n_rounds: int
    scoring_average: Estimate
    average_to_par: Estimate
    total_to_par: int
    vs_player_average_to_par: float | None  # this tournament's average to par minus the player's overall average
    vs_other_rounds_to_par: Difference  # this tournament's rounds minus the player's other rounds (Welch)
    average_strokes_vs_field: float | None


class RoundConsistency(Result):
    n_rounds: int
    to_par_sd: SpreadEstimate
    mean_absolute_change: float | None  # average size of the change in score to par from one round to the next
    best_round_to_par: int | None
    worst_round_to_par: int | None


class PlayerTrend(Result):
    player_id: int
    player_name: str
    seasons: tuple[str, ...]
    n_rounds: int
    incomplete_rounds_excluded: int
    rounds: tuple[RoundPoint, ...]
    tournaments: tuple[TournamentComparison, ...]
    scoring_average: Estimate
    average_to_par: Estimate
    average_strokes_vs_field: Estimate
    to_par_trend: Trend  # change in tournament average to par per tournament played, in date order
    by_par_type: ScoringBreakdown
    consistency: RoundConsistency
    field_basis: FieldBasis | None = None  # what strokes_vs_field is measured against; None without a field
    warnings: tuple[str, ...] = ()


class PlayerSummary(Result):
    player_id: int
    player_name: str
    n_rounds: int
    scoring_average: Estimate
    average_to_par: Estimate
    to_par_sd: SpreadEstimate


class PlayerComparison(Result):
    n_rounds: int
    players: tuple[PlayerSummary, ...]
    between_player_share: float | None  # ICC: share of round-to-round variance that lies between players


def _round_point(r: PlayerRoundRecord, field_averages: FieldAverages | None) -> RoundPoint:
    field = (field_averages or {}).get((r.tournament_id, r.round_number))
    return RoundPoint(
        tournament_id=r.tournament_id, tournament_name=r.tournament_name, season=r.season,
        tournament_start=r.tournament_start, round_number=r.round_number, course_id=r.course_id,
        course_name=r.course_name, entry_type=r.entry_type, strokes=r.strokes, par=r.par, to_par=r.to_par,
        field_average=field, strokes_vs_field=r.strokes - field if field is not None else None,
    )


def _per_round(values: Iterable[tuple[tuple, float]]) -> Estimate:
    # Each round is its own cluster: for one player the rounds are the repeated observations.
    return clustered_mean(values)


def player_trend(
    rounds: Sequence[PlayerRoundRecord],
    player_id: int,
    *,
    seasons: Iterable[str] | None = None,
    field_averages: FieldAverages | None = None,
    field_basis: FieldBasis = "team_score_proxy",
    player_name: str | None = None,
) -> PlayerTrend:
    """Trend, tournament comparison and consistency for one player, optionally limited to some seasons.

    A player with no rounds gets an empty trend (every estimate "no_data") when `player_name` is given;
    otherwise an unknown player is an error.
    """
    own = [r for r in rounds if r.player_id == player_id]
    if own:
        name = own[0].player_name
    elif player_name is not None:
        name = player_name
    else:
        raise ValueError(f"no rounds for player {player_id}")
    selected = sorted(filter_rounds(own, seasons=seasons), key=lambda r: r.chronological_key)
    complete = [r for r in selected if r.is_complete]
    points = tuple(_round_point(r, field_averages) for r in complete)

    average_to_par = _per_round((r.round_key, r.to_par) for r in complete)
    n_tournaments = len({r.tournament_id for r in complete})
    tournaments = []
    for tournament_id in dict.fromkeys(r.tournament_id for r in complete):
        group = [r for r in complete if r.tournament_id == tournament_id]
        vs_field = [p.strokes_vs_field for p in points if p.tournament_id == tournament_id and p.strokes_vs_field is not None]
        t_to_par = _per_round((r.round_key, r.to_par) for r in group)
        tournaments.append(TournamentComparison(
            tournament_id=tournament_id, tournament_name=group[0].tournament_name, season=group[0].season,
            tournament_start=group[0].tournament_start,
            course_names=tuple(dict.fromkeys(r.course_name for r in group)), n_rounds=len(group),
            scoring_average=_per_round((r.round_key, r.strokes) for r in group), average_to_par=t_to_par,
            total_to_par=sum(r.to_par for r in group),
            vs_player_average_to_par=(t_to_par.mean - average_to_par.mean
                                      if t_to_par.mean is not None and average_to_par.mean is not None else None),
            # Rounds in one tournament share course and conditions, so the tournaments are the independent units.
            vs_other_rounds_to_par=mean_difference([r.to_par for r in group],
                                                   [r.to_par for r in complete if r.tournament_id != tournament_id],
                                                   n_clusters=n_tournaments),
            average_strokes_vs_field=sum(vs_field) / len(vs_field) if len(vs_field) == len(group) else None,
        ))

    to_par_values = [p.to_par for p in points]
    changes = [abs(b - a) for a, b in zip(to_par_values, to_par_values[1:])]
    warnings: tuple[str, ...] = ()
    if len(tournaments) < len(complete):
        warnings = (f"{len(complete)} rounds come from {len(tournaments)} tournaments: rounds in one tournament share a "
                    "course and conditions, so intervals that treat rounds as independent may be too narrow",)
    return PlayerTrend(
        player_id=player_id,
        player_name=name,
        seasons=tuple(dict.fromkeys(r.season for r in selected)),
        n_rounds=len(complete),
        incomplete_rounds_excluded=len(selected) - len(complete),
        rounds=points,
        tournaments=tuple(tournaments),
        scoring_average=_per_round((r.round_key, r.strokes) for r in complete),
        average_to_par=average_to_par,
        average_strokes_vs_field=_per_round(
            ((p.tournament_id, p.round_number), p.strokes_vs_field) for p in points if p.strokes_vs_field is not None
        ),
        to_par_trend=linear_trend([(i, t.average_to_par.mean) for i, t in enumerate(tournaments)
                                   if t.average_to_par.mean is not None]),
        by_par_type=scoring_by_par_type(selected, cluster_by="round"),
        consistency=RoundConsistency(
            n_rounds=len(to_par_values),
            to_par_sd=sd_with_interval(to_par_values),
            mean_absolute_change=sum(changes) / len(changes) if changes else None,
            best_round_to_par=min(to_par_values) if to_par_values else None,
            worst_round_to_par=max(to_par_values) if to_par_values else None,
        ),
        field_basis=field_basis if field_averages else None,
        warnings=warnings + ((FIELD_BASIS_NOTES[field_basis],) if field_averages else ()),
    )


def compare_players(rounds: Sequence[PlayerRoundRecord], *, seasons: Iterable[str] | None = None) -> PlayerComparison:
    """Side-by-side round scoring for every player, and how much of the variation lies between players."""
    complete = [r for r in filter_rounds(rounds, seasons=seasons) if r.is_complete]
    by_player: dict[int, list[PlayerRoundRecord]] = {}
    for r in sorted(complete, key=lambda r: r.chronological_key):
        by_player.setdefault(r.player_id, []).append(r)
    players = tuple(sorted(
        (PlayerSummary(
            player_id=pid, player_name=rs[0].player_name, n_rounds=len(rs),
            scoring_average=_per_round((r.round_key, r.strokes) for r in rs),
            average_to_par=_per_round((r.round_key, r.to_par) for r in rs),
            to_par_sd=sd_with_interval([r.to_par for r in rs]),
        ) for pid, rs in by_player.items()),
        key=lambda p: (p.average_to_par.mean, p.player_name),
    ))
    return PlayerComparison(
        n_rounds=len(complete),
        players=players,
        between_player_share=intraclass_correlation({pid: [r.to_par for r in rs] for pid, rs in by_player.items()}),
    )
