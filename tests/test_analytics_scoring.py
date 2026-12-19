import pytest
from pydantic import ValidationError

from asa_golf.analytics.records import HoleResult, PlayerRoundRecord, TeamResultRecord, filter_rounds, score_type
from asa_golf.analytics.scoring import scoring_by_par_type
from synthetic_rounds import PAR_66, PAR_70, synthetic_round, synthetic_team


@pytest.mark.parametrize("to_par, kind", [
    (-3, "eagle_or_better"), (-2, "eagle_or_better"), (-1, "birdie"), (0, "par"), (1, "bogey"),
    (2, "double_bogey_or_worse"), (5, "double_bogey_or_worse"),
])
def test_score_type_classification(to_par, kind):
    assert score_type(to_par) == kind


@pytest.mark.parametrize("start, first_three, final_three", [
    (1, [1, 2, 3], [16, 17, 18]),
    (10, [10, 11, 12], [7, 8, 9]),
    (17, [17, 18, 1], [14, 15, 16]),
    (18, [18, 1, 2], [15, 16, 17]),
])
def test_play_order_follows_the_starting_hole_and_wraps(start, first_three, final_three):
    numbers = [h.hole_number for h in synthetic_round(starting_hole=start).holes_in_play_order()]
    assert numbers[:3] == first_three and numbers[-3:] == final_three
    assert sorted(numbers) == list(range(1, 19))


def test_play_order_is_unknown_without_a_starting_hole_or_all_holes():
    assert synthetic_round(starting_hole=None).holes_in_play_order() is None
    partial = synthetic_round(holes_played=range(1, 10))
    assert not partial.is_complete and partial.holes_in_play_order() is None


def test_records_reject_duplicate_holes_and_player_fields_on_team_results():
    fields = synthetic_round().model_dump()
    hole = HoleResult(hole_number=1, par=4, strokes=4)
    with pytest.raises(ValidationError, match="more than once"):
        PlayerRoundRecord(**{**fields, "holes": [hole, hole]})
    with pytest.raises(ValidationError):
        TeamResultRecord(**{**synthetic_team("1001", 1, (290,)).model_dump(), "player_name": "Not allowed"})


def test_filter_rounds_by_season_and_entry_type():
    rounds = [synthetic_round(1, season="2023-24"), synthetic_round(2, entry_type="individual")]
    assert [r.player_id for r in filter_rounds(rounds, seasons=["2024-25"])] == [2]
    assert [r.player_id for r in filter_rounds(rounds, entry_types=["team"])] == [1]
    assert len(filter_rounds(rounds)) == 2


def test_par_type_averages_and_rates_on_known_scores():
    # SYNTHETIC: birdie on every par 5, bogey on every par 3, par elsewhere, for two players over two rounds.
    offsets = {2: -1, 8: -1, 13: -1, 18: -1, 3: 1, 6: 1, 12: 1, 16: 1}
    rounds = [synthetic_round(p, round_number=n, to_par=offsets) for p in (1, 2) for n in (1, 2)]
    scoring = scoring_by_par_type(rounds)
    par3, par4, par5 = scoring.for_par(3), scoring.for_par(4), scoring.for_par(5)
    assert (par3.n_holes, par4.n_holes, par5.n_holes) == (16, 40, 16)
    assert (par3.average_strokes.mean, par3.average_to_par.mean) == (4.0, 1.0)
    assert (par4.average_to_par.mean, par5.average_to_par.mean) == (0.0, -1.0)
    assert par3.score_types["bogey"].value == 1.0 and par5.score_types["birdie"].value == 1.0
    assert par4.score_types["par"].count == 40 and par4.score_types["double_bogey_or_worse"].count == 0
    assert scoring.overall.average_to_par.mean == 0.0 and scoring.overall.n_holes == 72
    assert scoring.cluster_level == "player" and par3.average_to_par.n_clusters == 2
    assert (par3.n_rounds, par3.n_players) == (4, 2)


def test_rates_sum_to_one_and_double_bogeys_are_counted():
    scoring = scoring_by_par_type([synthetic_round(to_par={1: 3, 2: -2, 4: 2})])
    overall = scoring.overall.score_types
    assert sum(p.value for p in overall.values()) == pytest.approx(1.0)
    assert overall["double_bogey_or_worse"].count == 2 and overall["eagle_or_better"].count == 1


def test_pars_without_holes_report_zero_samples():
    scoring = scoring_by_par_type([synthetic_round(pars=PAR_66, course_id="SYN-C66")])
    par5 = scoring.for_par(5)
    assert par5.n_holes == 0
    assert par5.average_to_par.status == "no_data" and par5.average_to_par.mean is None
    assert par5.score_types["birdie"].value is None
    assert scoring.cluster_level == "round"


def test_different_course_pars_are_pooled_by_par_value():
    on_72 = synthetic_round(to_par={13: -1})
    on_70 = synthetic_round(pars=PAR_70, course_id="SYN-C70", tournament_id="SYN-T2", to_par={13: 1})
    scoring = scoring_by_par_type([on_72, on_70])
    assert scoring.for_par(5).n_holes == 4 + 2
    assert scoring.for_par(5).average_to_par.mean == pytest.approx(0.0)
    assert scoring.for_par(4).n_holes == 10 + 12


def test_incomplete_rounds_contribute_the_holes_they_recorded():
    scoring = scoring_by_par_type([synthetic_round(holes_played=range(1, 10))])
    assert scoring.n_holes == 9 and scoring.incomplete_rounds == 1
