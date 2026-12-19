from datetime import date

import pytest

from asa_golf.analytics.holes import hole_stats, rank_holes
from synthetic_rounds import PAR_70, PAR_72, synthetic_round


def _rounds():
    # SYNTHETIC: two players, three rounds each, on two courses whose hole 2 has a different par.
    on_72 = [synthetic_round(p, round_number=n, to_par={13: 1, 2: -1}) for p in (1, 2) for n in (1, 2, 3)]
    on_70 = [synthetic_round(p, pars=PAR_70, course_id="SYN-C70", tournament_id="SYN-T2", round_number=n, to_par={2: 1})
             for p in (1, 2) for n in (1, 2, 3)]
    return on_72 + on_70


def _hole(stats, course, number):
    return next(h for h in stats if h.course_id == course and h.hole_number == number)


def test_holes_are_grouped_by_course_hole_and_par():
    stats = hole_stats(_rounds())
    assert len(stats) == 36
    on_72, on_70 = _hole(stats, "SYN-C72", 2), _hole(stats, "SYN-C70", 2)
    assert (on_72.par, on_72.average_to_par.mean, on_72.average_strokes) == (5, -1.0, 4.0)
    assert (on_70.par, on_70.average_to_par.mean, on_70.average_strokes) == (4, 1.0, 5.0)
    assert on_72.n_scores == 6 and on_72.n_players == 2 and on_72.average_to_par.n_clusters == 2
    assert on_72.yards_min == on_72.yards_max == 102


def test_holes_are_compared_with_holes_of_the_same_par():
    stats = hole_stats(_rounds())
    # Par 5s on the synthetic par-72 course average 0 to par: hole 2 is -1 and hole 13 is +1.
    assert _hole(stats, "SYN-C72", 2).vs_par_type_average == pytest.approx(-1.0)
    assert _hole(stats, "SYN-C72", 13).vs_par_type_average == pytest.approx(1.0)


def test_best_and_worst_holes_are_ranked_relative_to_par_within_each_course():
    rankings = {r.course_id: r for r in rank_holes(hole_stats(_rounds()), count=1)}
    assert rankings["SYN-C72"].best[0].hole_number == 2 and rankings["SYN-C72"].worst[0].hole_number == 13
    assert rankings["SYN-C70"].worst[0].hole_number == 2
    assert rankings["SYN-C72"].not_ranked == ()


def test_a_hole_whose_par_changed_is_not_pooled():
    # SYNTHETIC: the same course with hole 1 set up as a par 5 in a second event.
    pars_with_long_first = (5,) + PAR_72[1:]
    rounds = [synthetic_round(1), synthetic_round(1, pars=pars_with_long_first, tournament_id="SYN-T2")]
    first_holes = [h for h in hole_stats(rounds) if h.hole_number == 1]
    assert sorted(h.par for h in first_holes) == [4, 5]


def test_holes_with_too_few_scores_are_not_ranked():
    ranking = rank_holes(hole_stats([synthetic_round(1)]), min_scores=2)[0]
    assert ranking.best == () and ranking.worst == ()
    assert ranking.not_ranked == tuple(range(1, 19))


def test_consistency_and_score_types_on_one_hole():
    rounds = [synthetic_round(1, round_number=n, to_par={5: d}) for n, d in enumerate((-1, 0, 1), start=1)]
    hole = _hole(hole_stats(rounds), "SYN-C72", 5)
    assert hole.to_par_sd == 1.0 and hole.average_strokes == 4.0
    assert hole.score_types["birdie"].count == 1 and hole.score_types["bogey"].count == 1
    assert hole.cluster_level == "round"


def test_grouping_by_tournament_separates_events_on_the_same_course():
    rounds = [synthetic_round(1), synthetic_round(1, tournament_id="SYN-T2", start=date(2025, 4, 1))]
    assert len(hole_stats(rounds)) == 18
    by_event = hole_stats(rounds, group_by="tournament")
    assert len(by_event) == 36 and {h.tournament_id for h in by_event} == {"SYN-T1", "SYN-T2"}
