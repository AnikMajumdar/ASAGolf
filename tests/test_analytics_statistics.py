import math
import statistics

import pytest

from asa_golf.analytics.statistics import (
    chi2_ppf,
    clustered_mean,
    clustered_proportion,
    intraclass_correlation,
    linear_trend,
    mean_difference,
    paired_comparison,
    sd_with_interval,
    t_cdf,
    t_ppf,
    t_two_sided_p,
)


@pytest.mark.parametrize("p, df, expected", [
    (0.975, 1, 12.706204736), (0.975, 4, 2.776445105), (0.975, 29, 2.045229642), (0.025, 4, -2.776445105),
])
def test_t_quantiles_match_published_tables(p, df, expected):
    assert t_ppf(p, df) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize("p, df, expected", [(0.975, 5, 12.832501994), (0.025, 5, 0.831211613), (0.95, 1, 3.841458821)])
def test_chi_square_quantiles_match_published_tables(p, df, expected):
    assert chi2_ppf(p, df) == pytest.approx(expected, abs=1e-6)


def test_t_tail_probabilities():
    assert t_two_sided_p(2.0, 10) == pytest.approx(0.0733880, abs=1e-6)
    assert t_cdf(0.0, 7) == pytest.approx(0.5)


def test_clustered_mean_with_one_value_per_cluster_is_the_ordinary_t_interval():
    values = [1.0, 2.0, 4.0, 7.0]
    est = clustered_mean(enumerate(values))
    se = statistics.stdev(values) / 2
    assert (est.mean, est.df, est.status) == (3.5, 3, "ok")
    assert est.se == pytest.approx(se)
    assert est.ci.low == pytest.approx(3.5 - t_ppf(0.975, 3) * se)


def test_clustered_mean_counts_clusters_not_observations():
    # SYNTHETIC: three players with three identical values each.
    est = clustered_mean([("a", 1.0)] * 3 + [("b", 3.0)] * 3 + [("c", 2.0)] * 3)
    assert (est.n, est.n_clusters, est.df) == (9, 3, 2)
    assert est.se == pytest.approx(math.sqrt(1 / 3))  # 3 / 2 * ((-3)^2 + 3^2 + 0^2) / 9^2
    assert est.se > statistics.stdev([1, 1, 1, 3, 3, 3, 2, 2, 2]) / 3


def test_estimates_report_missing_and_insufficient_data():
    empty = clustered_mean([])
    assert (empty.status, empty.mean, empty.ci) == ("no_data", None, None)
    one_cluster = clustered_mean([("a", 2.0), ("a", 4.0)])
    assert (one_cluster.status, one_cluster.mean, one_cluster.ci) == ("insufficient", 3.0, None)
    two_clusters = clustered_mean([("a", 1.0), ("b", 2.0)])
    assert (two_clusters.status, two_clusters.mean, two_clusters.ci) == ("insufficient", 1.5, None)
    three_clusters = clustered_mean([("a", 1.0), ("b", 2.0), ("c", 4.0)])
    assert three_clusters.status == "ok" and any("approximate" in w for w in three_clusters.warnings)


def test_bounded_intervals_are_clipped_and_flagged():
    est = clustered_mean([(i, v) for i, v in enumerate([0.0, 1.0, 1.0])], bounds=(0.0, 1.0))
    assert est.ci.low >= 0.0 and est.ci.high == 1.0
    assert any("clipped" in w for w in est.warnings)


def test_proportion_with_zero_denominator_and_zero_rate():
    empty = clustered_proportion([])
    assert (empty.status, empty.value, empty.ci) == ("no_data", None, None)
    zero = clustered_proportion([(i, False) for i in range(10)])
    assert zero.value == 0.0 and zero.ci.low == 0.0
    assert zero.ci.high == pytest.approx(0.2775, abs=1e-4)  # Wilson upper bound for 0 of 10
    every = clustered_proportion([(i, True) for i in range(10)])
    assert every.value == 1.0 and every.ci.high == 1.0


def test_proportion_interval_widens_when_observations_are_clustered():
    # SYNTHETIC: a 50% rate from 20 independent holes, and from two players whose holes always agree.
    independent = clustered_proportion([(i, i % 2 == 0) for i in range(20)])
    clustered = clustered_proportion([(c, c in "ab") for c in "abcd" for _ in range(5)])
    assert independent.value == clustered.value == 0.5
    assert clustered.design_effect > independent.design_effect >= 1.0
    assert clustered.ci.high - clustered.ci.low > independent.ci.high - independent.ci.low


def test_paired_comparison_effect_size_and_test():
    c = paired_comparison("synthetic", enumerate([1.0, 2.0, 3.0, 4.0]))
    sd = statistics.stdev([1.0, 2.0, 3.0, 4.0])
    assert c.difference.mean == 2.5 and c.n_pairs == 4
    assert c.effect_size_dz == pytest.approx(2.5 / sd)
    assert c.t_statistic == pytest.approx(2.5 / (sd / 2))
    assert c.p_value == pytest.approx(0.0305, abs=5e-4)


def test_paired_comparison_without_variation_has_no_test():
    c = paired_comparison("synthetic", [(i, 0.5) for i in range(4)])
    assert c.difference.mean == 0.5
    assert (c.t_statistic, c.p_value, c.effect_size_dz) == (None, None, None)


def test_sd_interval_and_small_samples():
    spread = sd_with_interval([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    assert spread.sd == pytest.approx(math.sqrt(3.5))
    assert spread.ci.low == pytest.approx(math.sqrt(5 * 3.5 / 12.832501994), abs=1e-6)
    assert spread.ci.high == pytest.approx(math.sqrt(5 * 3.5 / 0.831211613), abs=1e-6)
    assert sd_with_interval([3.0]).status == "insufficient"
    assert sd_with_interval([]).status == "no_data"
    two = sd_with_interval([1.0, 3.0])  # two values: an SD, but an interval on 1 df is not reported
    assert (two.sd, two.ci, two.status) == (pytest.approx(math.sqrt(2)), None, "insufficient")


def test_intraclass_correlation():
    assert intraclass_correlation({"a": [1, 2, 3], "b": [4, 5, 6]}) == pytest.approx(12.5 / 15.5)
    assert intraclass_correlation({"a": [1, 3], "b": [1, 3]}) == 0.0
    assert intraclass_correlation({"a": [1, 2]}) is None


def test_welch_difference():
    d = mean_difference([1.0, 2.0, 3.0], [4.0, 6.0, 8.0])
    assert d.difference == -4.0
    assert d.se == pytest.approx(math.sqrt(5 / 3))
    assert d.df == pytest.approx((5 / 3) ** 2 / ((1 / 3) ** 2 / 2 + (4 / 3) ** 2 / 2))
    assert mean_difference([1.0], [2.0, 3.0]).status == "insufficient"
    assert mean_difference([], [1.0]).status == "no_data"
    assert (mean_difference([1.0, 2.0], [4.0, 6.0, 8.0]).status, mean_difference([1.0, 2.0], [4.0, 6.0, 8.0]).ci) == (
        "insufficient", None)
    clustered = mean_difference([1.0, 2.0, 3.0], [4.0, 6.0, 8.0], n_clusters=2)
    assert (clustered.difference, clustered.ci, clustered.status) == (-4.0, None, "insufficient")


def test_linear_trend():
    assert linear_trend([(0, 1.0), (1, 3.0), (2, 5.0)]).slope == pytest.approx(2.0)
    assert linear_trend([(0, 1.0), (1, 2.0), (2, 4.0), (3, 4.0)]).slope == pytest.approx(1.1)
    assert linear_trend([(0, 1.0), (1, 2.0)]).status == "insufficient"
    assert linear_trend([(1, 1.0), (1, 2.0), (1, 3.0)]).status == "insufficient"
    assert linear_trend([]).status == "no_data"


def test_absorbed_slope_recovers_an_effect_net_of_group_effects():
    from asa_golf.analytics.statistics import absorbed_slope

    # SYNTHETIC, unbalanced: y = 0.5 * x + hole effect + player effect, with no noise.
    hole = {"h1": 0.3, "h2": -0.2, "h3": 0.1}
    player = {"p1": 1.0, "p2": -0.5, "p3": 0.25}
    rows = [(p, (h, p), x, 0.5 * x + hole[h] + player[p])
            for p in player for h in hole for x in (0, 1) if (p, h, x) not in {("p1", "h1", 1), ("p2", "h3", 0)}]
    fitted = absorbed_slope(rows)
    assert fitted.status == "ok" and fitted.estimate == pytest.approx(0.5) and fitted.n_clusters == 3

    confounded = absorbed_slope([(p, (h,), float(h == "late"), 1.0) for p in "abc" for h in ("early", "late")])
    assert confounded.status == "insufficient" and confounded.estimate is None
    assert absorbed_slope([]).status == "no_data"
