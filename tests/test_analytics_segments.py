import math

import pytest

from asa_golf.analytics.segments import segment_analysis
from synthetic_rounds import synthetic_round


def test_shotgun_start_uses_the_holes_actually_played_first_and_last():
    # SYNTHETIC: a start on hole 10 means holes 10-12 are played first and holes 7-9 last.
    r = synthetic_round(starting_hole=10, to_par={10: 1, 11: 1, 12: 1, 7: -1, 8: -1, 9: -1})
    seg = segment_analysis([r])
    assert seg.segment("first_three").average_to_par_per_hole.mean == 1.0
    assert seg.segment("final_three").average_to_par_per_hole.mean == -1.0
    assert seg.segment("middle_twelve").average_to_par_per_hole.mean == 0.0
    assert seg.finish_minus_start.difference.mean == -2.0
    assert seg.starting_holes == {10: 1}


def test_the_same_scores_fall_in_different_segments_for_different_starts():
    offsets = {1: 2, 2: 2, 3: 2}
    from_one = segment_analysis([synthetic_round(starting_hole=1, to_par=offsets)])
    from_ten = segment_analysis([synthetic_round(starting_hole=10, to_par=offsets)])
    assert from_one.segment("first_three").average_to_par_per_hole.mean == 2.0
    assert from_ten.segment("first_three").average_to_par_per_hole.mean == 0.0
    assert from_ten.segment("middle_twelve").average_to_par_per_hole.mean == 0.5  # holes 1-3 are played 10th to 12th


def test_segment_par_mix_depends_on_the_start():
    seg = segment_analysis([synthetic_round(starting_hole=16)])
    assert seg.segment("first_three").average_par_per_hole == 4.0  # holes 16, 17, 18: par 3, 4, 5
    assert seg.segment("final_three").average_par_per_hole == pytest.approx(13 / 3)  # holes 13, 14, 15: par 5, 4, 4
    assert seg.segment("first_three").average_strokes_per_hole.mean == 4.0


def test_rounds_without_a_starting_hole_or_all_holes_are_excluded_and_counted():
    rounds = [synthetic_round(1), synthetic_round(2, starting_hole=None), synthetic_round(3, holes_played=range(1, 16))]
    seg = segment_analysis(rounds)
    assert seg.n_rounds_used == 1
    assert seg.excluded_rounds == {"starting hole unknown": 1, "incomplete round": 1}


def test_no_usable_rounds_gives_no_data():
    seg = segment_analysis([synthetic_round(starting_hole=None)])
    assert seg.n_rounds_used == 0
    assert seg.finish_minus_start.difference.status == "no_data"
    assert seg.segment("first_three").average_par_per_hole is None


def test_finish_minus_start_is_paired_within_rounds_and_clustered_by_player():
    # SYNTHETIC: three players, two rounds each (one from hole 1, one from hole 10); each player's final three
    # holes are played over par by a player-specific amount.
    rounds = []
    for player, extra in ((1, 1), (2, 2), (3, 3)):
        for number, start, final in ((1, 1, (16, 17, 18)), (2, 10, (7, 8, 9))):
            rounds.append(synthetic_round(player, round_number=number, starting_hole=start, to_par={h: extra for h in final}))
    seg = segment_analysis(rounds)
    c = seg.finish_minus_start
    assert (c.n_pairs, c.n_clusters, seg.cluster_level) == (6, 3, "player")
    assert c.difference.mean == pytest.approx(2.0) and c.difference.df == 2
    assert c.difference.se == pytest.approx(math.sqrt(1 / 3))  # 3 / 2 * ((-2)^2 + 0^2 + 2^2) / 6^2
    assert c.cluster_means.n == 3 and c.cluster_means.mean == pytest.approx(2.0)
    assert c.p_value is not None and 0 < c.p_value < 1


def test_start_vs_finish_is_not_identifiable_when_every_round_starts_on_hole_one():
    rounds = [synthetic_round(p, round_number=n, to_par={16: 1}) for p in (1, 2, 3) for n in (1, 2)]
    seg = segment_analysis(rounds)
    assert seg.finish_minus_start.difference.mean == pytest.approx(1 / 3)  # raw: just hole 16 being harder
    assert seg.holes_played_first_and_last == 0
    assert seg.finish_minus_start_within_hole.status == "insufficient"
    assert seg.finish_minus_start_within_hole.estimate is None


def test_within_hole_comparison_separates_a_late_round_effect_from_hole_difficulty():
    # SYNTHETIC: holes 1 and 15 are a stroke harder and hole 17 a stroke easier for everyone, and each of the final
    # three holes played costs an extra stroke. Starts on holes 1, 4 and 16 put holes 1-3 and 16-18 in both positions;
    # hole 15 is only ever among the final three, so it biases the raw comparison but not the within-hole one.
    rounds = []
    for player in (1, 2, 3):
        for number, start in ((1, 1), (2, 4), (3, 16)):
            base = synthetic_round(player, round_number=number, starting_hole=start)
            final = [h.hole_number for h in base.holes_in_play_order()[-3:]]
            offsets = {1: 1, 15: 1, 17: -1}
            offsets = {h: offsets.get(h, 0) + (1 if h in final else 0) for h in range(1, 19)}
            rounds.append(synthetic_round(player, round_number=number, starting_hole=start, to_par=offsets))
    seg = segment_analysis(rounds)
    within = seg.finish_minus_start_within_hole
    assert seg.holes_played_first_and_last == 6 and seg.scores_on_those_holes == 6 * 3 * 2
    assert within.status == "ok" and within.estimate == pytest.approx(1.0)
    assert within.n_clusters == 3
    assert seg.finish_minus_start.difference.mean == pytest.approx(10 / 9)  # raw: hole 15's difficulty leaks in
