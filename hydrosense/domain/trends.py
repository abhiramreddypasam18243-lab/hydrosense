"""Trend tests for groundwater series (spec section 7.3). Pure functions, no I/O.

Mann-Kendall: S = sum over pairs i < j of sign(x_j - x_i). With no trend, S is about normal with
mean 0 and variance n(n-1)(2n+5)/18 (minus a correction for ties). Z uses a continuity
correction of 1, and the two-sided p-value is erfc(|Z| / sqrt 2).
Sen's slope: the median of all pairwise slopes (x_j - x_i) / (t_j - t_i); robust to outliers.
Regional Kendall (Helsel and Frans 2006, Environ. Sci. Technol. 40(13)): Mann-Kendall on each
well separately; the district S and variance are the sums over wells, and the slope is the
median of all within-well pairwise slopes. Every comparison stays inside one well, so wells
joining or leaving the network cannot bias it. Wells are treated as independent, which makes
p-values somewhat optimistic when nearby wells move together.
Depth is metres below ground, so a positive slope means the water table is falling.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

import numpy as np

MIN_YEARS = 10
MIN_WELLS = 3
ALPHA = 0.05


@dataclass(frozen=True)
class MannKendall:
    n: int
    s: int
    var_s: float
    z: float
    p: float


@dataclass(frozen=True)
class Trend:
    n: int
    slope: float  # m per year (positive = deeper = falling water table)
    p: float
    label: str


@dataclass(frozen=True)
class RegionalTrend:
    n_wells: int
    slope: float
    p: float
    label: str


def _label(slope: float, p: float, alpha: float) -> str:
    if p < alpha and slope > 0:
        return "Falling water table"
    if p < alpha and slope < 0:
        return "Rising water table"
    return "No significant trend"


def _pairwise_slopes(t: np.ndarray, x: np.ndarray) -> np.ndarray:
    i, j = np.triu_indices(len(x), k=1)
    dt = t[j] - t[i]
    keep = dt != 0
    return (x[j] - x[i])[keep] / dt[keep]


def mann_kendall(x) -> MannKendall:
    x = np.asarray(x, dtype=float)
    n = len(x)
    s = 0
    for i in range(n - 1):
        s += int(np.sign(x[i + 1 :] - x[i]).sum())
    ties = Counter(x.tolist())
    tie_term = sum(t * (t - 1) * (2 * t + 5) for t in ties.values() if t > 1)
    var_s = (n * (n - 1) * (2 * n + 5) - tie_term) / 18
    if var_s <= 0:
        return MannKendall(n, s, var_s, 0.0, 1.0)
    if s > 0:
        z = (s - 1) / math.sqrt(var_s)
    elif s < 0:
        z = (s + 1) / math.sqrt(var_s)
    else:
        z = 0.0
    return MannKendall(n, s, var_s, z, math.erfc(abs(z) / math.sqrt(2)))


def sens_slope(t, x) -> float:
    return float(np.median(_pairwise_slopes(np.asarray(t, float), np.asarray(x, float))))


def trend(t, x, min_years: int = MIN_YEARS, alpha: float = ALPHA) -> Trend:
    t, x = np.asarray(t, dtype=float), np.asarray(x, dtype=float)
    ok = ~np.isnan(x)
    t, x = t[ok], x[ok]
    if len(x) < min_years:
        return Trend(len(x), math.nan, math.nan, "Insufficient history")
    mk = mann_kendall(x)
    slope = sens_slope(t, x)
    return Trend(len(x), slope, mk.p, _label(slope, mk.p, alpha))


def regional_trend(
    series, min_years: int = MIN_YEARS, min_wells: int = MIN_WELLS, alpha: float = ALPHA
) -> RegionalTrend:
    """Regional Kendall trend over several wells; ``series`` is a list of (years, depths)."""
    s_total, var_total, slopes, used = 0, 0.0, [], 0
    for t, x in series:
        t, x = np.asarray(t, dtype=float), np.asarray(x, dtype=float)
        ok = ~np.isnan(x)
        t, x = t[ok], x[ok]
        if len(x) < min_years:
            continue
        mk = mann_kendall(x)
        s_total += mk.s
        var_total += mk.var_s
        slopes.append(_pairwise_slopes(t, x))
        used += 1
    if used < min_wells or var_total <= 0:
        return RegionalTrend(used, math.nan, math.nan, "Insufficient history")
    if s_total > 0:
        z = (s_total - 1) / math.sqrt(var_total)
    elif s_total < 0:
        z = (s_total + 1) / math.sqrt(var_total)
    else:
        z = 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    slope = float(np.median(np.concatenate(slopes)))
    return RegionalTrend(used, slope, p, _label(slope, p, alpha))
