from datetime import date

import pytest

from asa_golf.analytics.player_trends import compare_players, player_trend
from synthetic_rounds import synthetic_round


def _rounds():
    # SYNTHETIC: player 1 plays one event in 2023-24 and two rounds of another in 2024-25 (listed out of order);
    # player 2 must never leak into player 1's trend.
    return [
        synthetic_round(1, tournament_id="SYN-B", start=date(2025, 3, 1), round_number=2, to_par={1: 2}),
        synthetic_round(1, tournament_id="SYN-B", start=date(2025, 3, 1), round_number=1, to_par={1: 4}),
        synthetic_round(1, tournament_id="SYN-A", start=date(2024, 3, 1), season="2023-24"),
        synthetic_round(2, tournament_id="SYN-A", start=date(2024, 3, 1), season="2023-24", to_par={1: 9}),
    ]


def test_player_trend_orders_rounds_and_compares_tournaments():
    trend = player_trend(_rounds(), 1)
    assert [(p.tournament_id, p.round_number) for p in trend.rounds] == [("SYN-A", 1), ("SYN-B", 1), ("SYN-B", 2)]
    assert [p.to_par for p in trend.rounds] == [0, 4, 2]
    assert (trend.average_to_par.mean, trend.scoring_average.mean) == (2.0, 74.0)
    second = trend.tournaments[1]
    assert (second.n_rounds, second.total_to_par, second.average_to_par.mean) == (2, 6, 3.0)
    assert second.vs_player_average_to_par == 1.0
    assert (second.vs_other_rounds_to_par.difference, second.vs_other_rounds_to_par.status) == (3.0, "insufficient")
    assert trend.consistency.mean_absolute_change == 3.0  # |4 - 0| and |2 - 4|
    assert (trend.consistency.best_round_to_par, trend.consistency.worst_round_to_par) == (0, 4)
    assert trend.seasons == ("2023-24", "2024-25")
    assert trend.to_par_trend.status == "insufficient"  # two tournaments are not a trend
    assert any("share a course" in w for w in trend.warnings)


def test_season_filter_and_missing_players():
    in_season = player_trend(_rounds(), 1, seasons=["2024-25"])
    assert (in_season.n_rounds, in_season.seasons) == (2, ("2024-25",))
    empty = player_trend(_rounds(), 1, seasons=["2022-23"])
    assert empty.n_rounds == 0 and empty.average_to_par.status == "no_data"
    assert empty.consistency.to_par_sd.status == "no_data"
    with pytest.raises(ValueError, match="no rounds"):
        player_trend(_rounds(), 99)
    no_rounds = player_trend(_rounds(), 99, player_name="Synthetic Player 99")
    assert no_rounds.n_rounds == 0 and no_rounds.scoring_average.status == "no_data"


def test_trend_over_three_tournaments():
    rounds = [synthetic_round(1, tournament_id=f"SYN-{i}", start=date(2025, 1, 1 + i), to_par={1: i}) for i in range(3)]
    trend = player_trend(rounds, 1).to_par_trend
    assert trend.status == "ok" and trend.slope == pytest.approx(1.0)


def test_incomplete_rounds_are_left_out_of_round_level_metrics():
    rounds = [synthetic_round(1), synthetic_round(1, round_number=2, holes_played=range(1, 10))]
    trend = player_trend(rounds, 1)
    assert trend.n_rounds == 1 and trend.incomplete_rounds_excluded == 1
    assert trend.by_par_type.n_holes == 27


def test_field_adjusted_scores_use_the_supplied_field_average():
    trend = player_trend([synthetic_round(1)], 1, field_averages={("SYN-T1", 1): 74.5})
    assert trend.rounds[0].strokes_vs_field == -2.5
    assert trend.tournaments[0].average_strokes_vs_field == -2.5
    assert trend.field_basis == "team_score_proxy" and any("not a true field scoring average" in w for w in trend.warnings)
    without = player_trend([synthetic_round(1)], 1)
    assert without.rounds[0].strokes_vs_field is None and without.field_basis is None
    assert not any("proxy" in w for w in without.warnings)


def test_player_comparison_and_between_player_share():
    rounds = ([synthetic_round(1, round_number=n, to_par={1: d}) for n, d in ((1, 0), (2, 1), (3, 2))]
              + [synthetic_round(2, round_number=n, to_par={1: d}) for n, d in ((1, 4), (2, 5), (3, 6))])
    comparison = compare_players(rounds)
    assert [p.player_id for p in comparison.players] == [1, 2]
    assert comparison.players[0].average_to_par.mean == 1.0 and comparison.players[0].to_par_sd.sd == 1.0
    assert comparison.between_player_share == pytest.approx(23 / 26)


def test_tournament_compared_with_the_players_other_rounds():
    # SYNTHETIC: three rounds in each of three events; the second event is 3.5 strokes worse than the others.
    events = (("SYN-A", date(2025, 3, 1), (0, 1, 2)), ("SYN-B", date(2025, 4, 1), (4, 5, 6)),
              ("SYN-C", date(2025, 5, 1), (1, 2, 3)))
    rounds = [synthetic_round(1, tournament_id=t, start=start, round_number=n, to_par={1: d})
              for t, start, values in events for n, d in enumerate(values, start=1)]
    worse = player_trend(rounds, 1).tournaments[1].vs_other_rounds_to_par
    assert (worse.difference, worse.status) == (3.5, "ok")
    assert worse.se == pytest.approx((1 / 3 + 1.1 / 6) ** 0.5)

    # With two events the comparison rests on two independent units, so it gets no interval.
    later = player_trend([r for r in rounds if r.tournament_id != "SYN-C"], 1).tournaments[1].vs_other_rounds_to_par
    assert (later.difference, later.status, later.ci) == (4.0, "insufficient", None)
