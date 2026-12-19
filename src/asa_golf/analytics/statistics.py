"""Statistical helpers for the analytics engine, using only the Python standard library.

Golf scores are repeated observations: holes are nested in rounds, rounds in players, and every player in a
round shares its course and conditions. Intervals here are cluster-robust, so observations from one cluster
(usually one player) are never treated as independent of each other.
"""

import math
from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from functools import lru_cache
from statistics import NormalDist
from typing import Literal

from pydantic import BaseModel, ConfigDict

CONFIDENCE_LEVEL = 0.95
MIN_CLUSTERS_FOR_INTERVAL = 3  # with 2 clusters a t interval has 1 df and is too unstable to report
FEW_CLUSTERS = 5  # intervals from fewer independent clusters than this are flagged as approximate

SampleStatus = Literal["no_data", "insufficient", "ok"]


# --- Distributions -----------------------------------------------------------------------------------------

def _beta_continued_fraction(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 500):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-15:
            break
    return h


def regularized_beta(a: float, b: float, x: float) -> float:
    """The regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _beta_continued_fraction(a, b, x) / a
    return 1.0 - front * _beta_continued_fraction(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    """Cumulative distribution function of Student's t."""
    tail = 0.5 * regularized_beta(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - tail if t >= 0 else tail


def t_two_sided_p(t: float, df: float) -> float:
    """Two-sided p-value for a t statistic, computed directly from the tail to keep precision."""
    return regularized_beta(df / 2.0, 0.5, df / (df + t * t))


@lru_cache(maxsize=4096)
def t_ppf(p: float, df: float) -> float:
    """Quantile function of Student's t."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be between 0 and 1")
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    low, high = 0.0, 1.0
    while t_cdf(high, df) < p:
        low, high = high, high * 2.0
    for _ in range(200):
        mid = (low + high) / 2.0
        if t_cdf(mid, df) < p:
            low = mid
        else:
            high = mid
        if high - low <= 1e-13 * max(1.0, high):
            break
    return (low + high) / 2.0


def _regularized_gamma_lower(a: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    log_front = -x + a * math.log(x) - math.lgamma(a)
    if x < a + 1.0:
        term = total = 1.0 / a
        ap = a
        for _ in range(1000):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-16:
                break
        return total * math.exp(log_front)
    tiny = 1e-300
    b = x + 1.0 - a
    c, d = 1.0 / tiny, 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = b + an / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        if abs(d * c - 1.0) < 1e-16:
            break
    return 1.0 - math.exp(log_front) * h


def chi2_cdf(x: float, df: float) -> float:
    return _regularized_gamma_lower(df / 2.0, x / 2.0)


@lru_cache(maxsize=4096)
def chi2_ppf(p: float, df: float) -> float:
    """Quantile function of the chi-square distribution."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be between 0 and 1")
    low, high = 0.0, max(1.0, float(df))
    while chi2_cdf(high, df) < p:
        low, high = high, high * 2.0
    for _ in range(300):
        mid = (low + high) / 2.0
        if chi2_cdf(mid, df) < p:
            low = mid
        else:
            high = mid
        if high - low <= 1e-13 * max(1.0, high):
            break
    return (low + high) / 2.0


def t_critical(df: float) -> float:
    return t_ppf(0.5 + CONFIDENCE_LEVEL / 2.0, df)


def z_critical() -> float:
    return NormalDist().inv_cdf(0.5 + CONFIDENCE_LEVEL / 2.0)


# --- Result models -----------------------------------------------------------------------------------------

class Result(BaseModel):
    model_config = ConfigDict(frozen=True)


class Interval(Result):
    low: float
    high: float
    level: float = CONFIDENCE_LEVEL


class Estimate(Result):
    """A mean with its sample sizes and, when there are at least two clusters, a cluster-robust interval."""

    n: int
    n_clusters: int
    mean: float | None
    sd: float | None
    se: float | None
    df: int | None
    ci: Interval | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


class Proportion(Result):
    """A rate (count / n). The interval is a Wilson interval on the design-effect-adjusted sample size."""

    count: int
    n: int
    n_clusters: int
    value: float | None
    ci: Interval | None
    design_effect: float | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


class PairedComparison(Result):
    """Mean of within-unit differences (for example final-three minus first-three holes of the same round)."""

    description: str
    n_pairs: int
    n_clusters: int
    difference: Estimate
    effect_size_dz: float | None
    t_statistic: float | None
    p_value: float | None
    cluster_means: Estimate
    warnings: tuple[str, ...] = ()


class SpreadEstimate(Result):
    """A standard deviation with a chi-square interval (assumes roughly normal, independent values)."""

    n: int
    sd: float | None
    ci: Interval | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


class Difference(Result):
    """Difference between two independent means (a minus b) with a Welch interval."""

    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    difference: float | None
    se: float | None
    df: float | None
    ci: Interval | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


class Trend(Result):
    """Least-squares slope of y on x with a t interval (needs at least three points)."""

    n_points: int
    slope: float | None
    se: float | None
    df: int | None
    ci: Interval | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


# --- Estimators --------------------------------------------------------------------------------------------

def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def sample_sd(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    m = sum(values) / len(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))


def _groups(observations: Iterable[tuple[Hashable, float]]) -> dict[Hashable, list[float]]:
    groups: dict[Hashable, list[float]] = defaultdict(list)
    for cluster, value in observations:
        groups[cluster].append(float(value))
    return groups


def clustered_mean(
    observations: Iterable[tuple[Hashable, float]], *, bounds: tuple[float, float] | None = None
) -> Estimate:
    """Mean of (cluster, value) observations with a cluster-robust (CR1) standard error.

    Var(mean) = k / (k - 1) * sum_c (sum_{i in c} (y_i - mean))^2 / n^2, with a t interval on k - 1 degrees of
    freedom, where k is the number of clusters. When every cluster holds one value this is the ordinary
    standard error s / sqrt(n). No interval is given with fewer than MIN_CLUSTERS_FOR_INTERVAL clusters.
    `bounds` clips the interval of a bounded quantity (such as a percentile) and says so in the warnings.
    """
    groups = _groups(observations)
    values = [v for vs in groups.values() for v in vs]
    n, k = len(values), len(groups)
    if n == 0:
        return Estimate(n=0, n_clusters=0, mean=None, sd=None, se=None, df=None, ci=None, status="no_data",
                        warnings=("no observations",))
    m = sum(values) / n
    sd = sample_sd(values)
    if k < MIN_CLUSTERS_FOR_INTERVAL:
        return Estimate(n=n, n_clusters=k, mean=m, sd=sd, se=None, df=None, ci=None, status="insufficient",
                        warnings=(f"fewer than {MIN_CLUSTERS_FOR_INTERVAL} independent clusters ({k}), so no interval",))
    sums = [sum(v - m for v in vs) for vs in groups.values()]
    se = math.sqrt(k / (k - 1) * sum(s * s for s in sums) / (n * n))
    half = t_critical(k - 1) * se
    warnings: tuple[str, ...] = ()
    if k < FEW_CLUSTERS:
        warnings += (f"only {k} independent clusters: the interval is approximate and wide",)
    if se == 0.0:
        warnings += ("no variation between observations: the interval has zero width",)
    low, high = m - half, m + half
    if bounds is not None and (low < bounds[0] or high > bounds[1]):
        low, high = max(low, bounds[0]), min(high, bounds[1])
        warnings += (f"interval clipped to the possible range {bounds[0]:g} to {bounds[1]:g}",)
    return Estimate(n=n, n_clusters=k, mean=m, sd=sd, se=se, df=k - 1, ci=Interval(low=low, high=high),
                    status="ok", warnings=warnings)


def _wilson(p: float, n: float, z: float) -> Interval:
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denominator
    # The bounds are exactly 0 at p = 0 and exactly 1 at p = 1; rounding can otherwise leave a tiny residue.
    low = 0.0 if p == 0.0 else max(0.0, centre - half)
    high = 1.0 if p == 1.0 else min(1.0, centre + half)
    return Interval(low=low, high=high)


def clustered_proportion(observations: Iterable[tuple[Hashable, bool]]) -> Proportion:
    """Rate of True among (cluster, flag) observations.

    The interval is a Wilson interval computed on the effective sample size n / design effect, where the
    design effect is the cluster-robust variance divided by the variance that independent observations
    would have (never below 1).
    """
    obs = [(cluster, 1.0 if flag else 0.0) for cluster, flag in observations]
    est = clustered_mean(obs)
    if est.n == 0:
        return Proportion(count=0, n=0, n_clusters=0, value=None, ci=None, design_effect=None, status="no_data",
                          warnings=("no observations",))
    count = int(sum(v for _, v in obs))
    p = count / est.n
    if est.status != "ok":
        return Proportion(count=count, n=est.n, n_clusters=est.n_clusters, value=p, ci=None, design_effect=None,
                          status="insufficient", warnings=est.warnings)
    warnings = tuple(w for w in est.warnings if "zero width" not in w)
    if 0.0 < p < 1.0 and est.se is not None:
        design_effect = max(1.0, est.se ** 2 / (p * (1.0 - p) / est.n))
    else:
        design_effect = 1.0
        warnings += ("design effect cannot be estimated when the rate is 0 or 1; the interval assumes independent observations",)
    ci = _wilson(p, est.n / design_effect, z_critical())
    return Proportion(count=count, n=est.n, n_clusters=est.n_clusters, value=p, ci=ci, design_effect=design_effect,
                      status="ok", warnings=warnings)


def paired_comparison(description: str, differences: Iterable[tuple[Hashable, float]]) -> PairedComparison:
    """Analyse within-unit differences, each tagged with its cluster.

    The main estimate is the cluster-robust mean difference with a t test on k - 1 degrees of freedom. The
    effect size dz is the mean difference divided by the standard deviation of the differences. As a check
    that does not depend on unequal cluster sizes, `cluster_means` averages each cluster's mean difference.
    """
    diffs = list(differences)
    est = clustered_mean(diffs)
    groups = _groups(diffs)
    cluster_means = clustered_mean((cluster, sum(vs) / len(vs)) for cluster, vs in groups.items())
    dz = est.mean / est.sd if est.mean is not None and est.sd else None
    t_stat = p_value = None
    if est.mean is not None and est.se and est.df:
        t_stat = est.mean / est.se
        p_value = t_two_sided_p(t_stat, est.df)
    return PairedComparison(description=description, n_pairs=est.n, n_clusters=est.n_clusters, difference=est,
                            effect_size_dz=dz, t_statistic=t_stat, p_value=p_value, cluster_means=cluster_means,
                            warnings=est.warnings)


def sd_with_interval(values: Sequence[float]) -> SpreadEstimate:
    """Sample SD with a chi-square interval. Each value is one independent unit, so an interval needs
    MIN_CLUSTERS_FOR_INTERVAL values; with fewer, the SD is reported without one."""
    n = len(values)
    if n == 0:
        return SpreadEstimate(n=0, sd=None, ci=None, status="no_data", warnings=("no observations",))
    if n < 2:
        return SpreadEstimate(n=n, sd=None, ci=None, status="insufficient", warnings=("a spread needs at least 2 values",))
    sd = sample_sd(values)
    assert sd is not None  # n >= 2
    if n < MIN_CLUSTERS_FOR_INTERVAL:
        return SpreadEstimate(n=n, sd=sd, ci=None, status="insufficient",
                              warnings=(f"fewer than {MIN_CLUSTERS_FOR_INTERVAL} values ({n}), so no interval",))
    df = n - 1
    alpha = 1.0 - CONFIDENCE_LEVEL
    ci = Interval(low=math.sqrt(df * sd * sd / chi2_ppf(1.0 - alpha / 2.0, df)),
                  high=math.sqrt(df * sd * sd / chi2_ppf(alpha / 2.0, df)))
    warnings = ("fewer than 5 values: the interval is wide",) if n < 5 else ()
    return SpreadEstimate(n=n, sd=sd, ci=ci, status="ok", warnings=warnings)


def intraclass_correlation(groups: Mapping[Hashable, Sequence[float]]) -> float | None:
    """One-way ANOVA estimate of the share of variance that lies between groups (ICC(1)), floored at 0."""
    gs = [[float(v) for v in g] for g in groups.values() if len(g) > 0]
    k, n = len(gs), sum(len(g) for g in gs)
    if k < 2 or n - k < 1:
        return None
    grand = sum(sum(g) for g in gs) / n
    means = [sum(g) / len(g) for g in gs]
    msb = sum(len(g) * (m - grand) ** 2 for g, m in zip(gs, means)) / (k - 1)
    msw = sum((v - m) ** 2 for g, m in zip(gs, means) for v in g) / (n - k)
    n0 = (n - sum(len(g) ** 2 for g in gs) / n) / (k - 1)
    denominator = msb + (n0 - 1.0) * msw
    if denominator <= 0.0:
        return None
    return max(0.0, (msb - msw) / denominator)


def mean_difference(a: Sequence[float], b: Sequence[float], *, n_clusters: int | None = None) -> Difference:
    """Welch difference a minus b. An interval needs MIN_CLUSTERS_FOR_INTERVAL values in each group and, when
    the values are grouped into clusters (for example rounds within tournaments), that many clusters in all."""
    n_a, n_b = len(a), len(b)
    mean_a, mean_b = mean(a), mean(b)
    if mean_a is None or mean_b is None:
        return Difference(n_a=n_a, n_b=n_b, mean_a=mean_a, mean_b=mean_b, difference=None, se=None, df=None, ci=None,
                          status="no_data", warnings=("both groups need observations",))
    diff = mean_a - mean_b
    if n_a < MIN_CLUSTERS_FOR_INTERVAL or n_b < MIN_CLUSTERS_FOR_INTERVAL:
        return Difference(n_a=n_a, n_b=n_b, mean_a=mean_a, mean_b=mean_b, difference=diff, se=None, df=None, ci=None,
                          status="insufficient",
                          warnings=(f"each group needs at least {MIN_CLUSTERS_FOR_INTERVAL} values for an interval",))
    if n_clusters is not None and n_clusters < MIN_CLUSTERS_FOR_INTERVAL:
        return Difference(n_a=n_a, n_b=n_b, mean_a=mean_a, mean_b=mean_b, difference=diff, se=None, df=None, ci=None,
                          status="insufficient",
                          warnings=(f"fewer than {MIN_CLUSTERS_FOR_INTERVAL} independent clusters ({n_clusters}), "
                                    "so no interval",))
    sd_a, sd_b = sample_sd(a), sample_sd(b)
    assert sd_a is not None and sd_b is not None  # each group has at least MIN_CLUSTERS_FOR_INTERVAL values
    va, vb = sd_a ** 2 / n_a, sd_b ** 2 / n_b
    se = math.sqrt(va + vb)
    if se == 0.0:
        df = float(n_a + n_b - 2)
        warnings: tuple[str, ...] = ("no variation in either group: the interval has zero width",)
    else:
        df = (va + vb) ** 2 / (va * va / (n_a - 1) + vb * vb / (n_b - 1))
        warnings = ()
    half = t_critical(df) * se
    return Difference(n_a=n_a, n_b=n_b, mean_a=mean_a, mean_b=mean_b, difference=diff, se=se, df=df,
                      ci=Interval(low=diff - half, high=diff + half), status="ok", warnings=warnings)


def linear_trend(points: Sequence[tuple[float, float]]) -> Trend:
    n = len(points)
    if n == 0:
        return Trend(n_points=0, slope=None, se=None, df=None, ci=None, status="no_data", warnings=("no points",))
    if n < 3:
        return Trend(n_points=n, slope=None, se=None, df=None, ci=None, status="insufficient",
                     warnings=("a trend needs at least 3 points",))
    xs, ys = [float(x) for x, _ in points], [float(y) for _, y in points]
    x_bar, y_bar = sum(xs) / n, sum(ys) / n
    sxx = sum((x - x_bar) ** 2 for x in xs)
    if sxx == 0.0:
        return Trend(n_points=n, slope=None, se=None, df=None, ci=None, status="insufficient",
                     warnings=("all points share the same x value",))
    slope = sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, ys)) / sxx
    intercept = y_bar - slope * x_bar
    df = n - 2
    se = math.sqrt(sum((y - intercept - slope * x) ** 2 for x, y in zip(xs, ys)) / df / sxx)
    half = t_critical(df) * se
    warnings = ("fewer than 5 points: the interval is wide",) if n < 5 else ()
    return Trend(n_points=n, slope=slope, se=se, df=df, ci=Interval(low=slope - half, high=slope + half), status="ok",
                 warnings=warnings)


class Coefficient(Result):
    """A regression slope after removing fixed effects, with a cluster-robust (CR1) interval."""

    n: int
    n_clusters: int
    estimate: float | None
    se: float | None
    df: int | None
    ci: Interval | None
    p_value: float | None
    status: SampleStatus
    warnings: tuple[str, ...] = ()


def absorbed_slope(rows: Sequence[tuple[Hashable, Sequence[Hashable], float, float]]) -> Coefficient:
    """Slope of y on x after removing a fixed effect for every grouping, with a CR1 standard error.

    Each row is (cluster, group keys, x, y). Fixed effects are removed by alternating projections: x and y
    are demeaned within each grouping in turn until nothing changes (the Frisch-Waugh-Lovell estimator).
    The slope is then sum(x~ y~) / sum(x~^2). If x has no variation left once the groups are removed, the
    slope cannot be identified from these data and no estimate is given. The variance uses CR1 with the
    small-sample factor (n - 1) / (n - p), where p counts the absorbed effects and the slope.
    """
    n = len(rows)
    if n == 0:
        return Coefficient(n=0, n_clusters=0, estimate=None, se=None, df=None, ci=None, p_value=None,
                           status="no_data", warnings=("no observations",))
    dims = len(rows[0][1])
    x = [float(r[2]) for r in rows]
    y = [float(r[3]) for r in rows]
    for _ in range(10_000):
        change = 0.0
        for d in range(dims):
            sums: dict[Hashable, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
            for i, r in enumerate(rows):
                acc = sums[r[1][d]]
                acc[0] += x[i]
                acc[1] += y[i]
                acc[2] += 1.0
            for i, r in enumerate(rows):
                sx, sy, count = sums[r[1][d]]
                change = max(change, abs(sx / count), abs(sy / count))
                x[i] -= sx / count
                y[i] -= sy / count
        if change < 1e-12:
            break
    clusters = {r[0] for r in rows}
    k = len(clusters)
    sxx = sum(v * v for v in x)
    if sxx < 1e-12:
        return Coefficient(n=n, n_clusters=k, estimate=None, se=None, df=None, ci=None, p_value=None,
                           status="insufficient",
                           warnings=("not identifiable: x does not vary once the fixed effects are removed",))
    beta = sum(a * b for a, b in zip(x, y)) / sxx
    params = 1 + sum(len({r[1][d] for r in rows}) for d in range(dims)) - max(dims - 1, 0)
    if k < MIN_CLUSTERS_FOR_INTERVAL or n - params < 1:
        return Coefficient(n=n, n_clusters=k, estimate=beta, se=None, df=None, ci=None, p_value=None,
                           status="insufficient",
                           warnings=(f"needs at least {MIN_CLUSTERS_FOR_INTERVAL} clusters and more observations than "
                                     "parameters for an interval",))
    scores: dict[Hashable, float] = defaultdict(float)
    for r, xi, yi in zip(rows, x, y):
        scores[r[0]] += xi * (yi - beta * xi)
    variance = (k / (k - 1)) * ((n - 1) / (n - params)) * sum(s * s for s in scores.values()) / (sxx * sxx)
    se = math.sqrt(variance)
    half = t_critical(k - 1) * se
    warnings: tuple[str, ...] = ()
    if k < FEW_CLUSTERS:
        warnings += (f"only {k} independent clusters: the interval is approximate and wide",)
    return Coefficient(n=n, n_clusters=k, estimate=beta, se=se, df=k - 1, ci=Interval(low=beta - half, high=beta + half),
                       p_value=t_two_sided_p(beta / se, k - 1) if se > 0 else None, status="ok", warnings=warnings)
