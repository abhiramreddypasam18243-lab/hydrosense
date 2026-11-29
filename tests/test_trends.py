"""Mann-Kendall, Sen's slope, trend labels (AC-23, AC-24) and the chain-linked index (D-20)."""

import math

import numpy as np
import pandas as pd
import pytest

from hydrosense.domain import trends as tr
from hydrosense.pipeline import trends as ptr


def test_mann_kendall_hand_example():
    # x = 1..5: every pair increases, S = 10; Var(S) = n(n-1)(2n+5)/18 = 5*4*15/18 = 16.667;
    # Z = (S - 1) / sqrt(Var) = 9 / 4.0825 = 2.2045; two-sided p = erfc(Z / sqrt 2) = 0.0275.
    mk = tr.mann_kendall([1, 2, 3, 4, 5])
    assert mk.s == 10
    assert mk.var_s == pytest.approx(16.6667, abs=1e-3)
    assert mk.z == pytest.approx(2.2045, abs=1e-3)
    assert mk.p == pytest.approx(math.erfc(2.2045 / math.sqrt(2)), abs=1e-4)


def test_mann_kendall_tie_correction():
    # x = 1, 1, 2, 3: pairs give S = 5 (one tie contributes 0). One tie group of size 2:
    # Var = (4*3*13 - 2*1*9) / 18 = (156 - 18) / 18 = 7.667.
    mk = tr.mann_kendall([1, 1, 2, 3])
    assert mk.s == 5
    assert mk.var_s == pytest.approx(138 / 18)


def test_sens_slope_is_median_of_pairwise_slopes():
    # Points (0,0), (1,1), (2,4): slopes 1, 2, 3 -> median 2.
    assert tr.sens_slope([0, 1, 2], [0, 1, 4]) == 2.0


def test_ac_23_falling_water_table_is_detected():
    rng = np.random.default_rng(23)
    years = np.arange(2000, 2020)
    depth = 10 + 0.5 * (years - 2000) + rng.normal(0, 0.3, len(years))  # deeper by 0.5 m/yr
    result = tr.trend(years, depth)
    assert result.slope == pytest.approx(0.5, abs=0.05)
    assert result.p < 0.05
    assert result.label == "Falling water table"


def test_ac_23_flat_series_has_no_significant_trend():
    rng = np.random.default_rng(7)
    years = np.arange(2000, 2020)
    result = tr.trend(years, 10 + rng.normal(0, 0.3, len(years)))
    assert result.label == "No significant trend"


def test_rising_water_table_label():
    years = np.arange(2000, 2015)
    assert tr.trend(years, 20 - 0.3 * (years - 2000)).label == "Rising water table"


def test_ac_24_fewer_than_10_years_is_insufficient():
    years = np.arange(2000, 2009)  # 9 years
    result = tr.trend(years, 10 + 0.5 * (years - 2000))
    assert result.label == "Insufficient history"
    assert math.isnan(result.slope) and math.isnan(result.p)
    assert result.n == 9


def test_missing_values_are_dropped_before_counting():
    years = np.arange(2000, 2012)
    depth = 10 + 0.5 * (years - 2000)
    depth[[2, 5, 7]] = np.nan  # 12 years, 3 missing -> 9 usable
    assert tr.trend(years, depth).label == "Insufficient history"


def wells_frame(rows):
    df = pd.DataFrame(
        rows, columns=["station_code", "district_id", "water_year", "season", "depth_m"]
    )
    df["outlier"] = False
    return df


def test_regional_kendall_hand_example():
    # Two wells, each 1..5 over five years: S = 10 + 10 = 20; Var = 2 * 16.667 = 33.33;
    # Z = (20 - 1) / sqrt(33.33) = 3.291; every pairwise slope is 1, so the slope is 1.
    years = [2000, 2001, 2002, 2003, 2004]
    series = [(years, [1, 2, 3, 4, 5]), (years, [1, 2, 3, 4, 5])]
    r = tr.regional_trend(series, min_years=5, min_wells=2)
    assert r.slope == 1.0
    assert r.p == pytest.approx(math.erfc((19 / math.sqrt(200 / 6)) / math.sqrt(2)), rel=1e-9)
    assert r.label == "Falling water table"
    assert r.n_wells == 2


def test_regional_trend_is_not_fooled_by_wells_joining_or_leaving():
    # Three shallow wells from 2000 and a 30 m well from 2003, all 0.5 m deeper a year. A plain
    # median jumps when the deep well joins; within-well slopes are all exactly 0.5.
    rows = []
    for y in range(2000, 2015):
        for code, base in (("A", 10.0), ("A2", 11.0), ("A3", 12.0)):
            rows.append((code, "TG-x", y, "pre", base + 0.5 * (y - 2000)))
        if y >= 2003:
            rows.append(("B", "TG-x", y, "pre", 30 + 0.5 * (y - 2000)))
    table = ptr.trend_table(wells_frame(rows)).set_index(["district_id", "season"])
    row = table.loc[("TG-x", "pre")]
    assert row["sen_slope_m_per_yr"] == pytest.approx(0.5)
    assert row["n_wells"] == 4
    assert row["label"] == "Falling water table"


def test_regional_trend_needs_three_long_wells():
    rows = []
    for y in range(2000, 2015):
        rows.append(("A", "AP-y", y, "post", 5.0 + 0.1 * (y - 2000)))
        rows.append(("B", "AP-y", y, "post", 6.0 + 0.1 * (y - 2000)))
    for y in range(2010, 2015):  # a third well, but only 5 years long
        rows.append(("C", "AP-y", y, "post", 7.0))
    row = ptr.trend_table(wells_frame(rows)).iloc[0]
    assert row["label"] == "Insufficient history"
    assert row["n_wells"] == 2


def test_no_drift_from_noisy_wells_without_trend():
    # 6 wells, 25 years of pure noise (sd 2 m): the regional slope stays near zero. (A chain of
    # yearly medians over few wells drifted by ~0.4 m/yr on real data; see D-20.)
    rng = np.random.default_rng(20)
    rows = [
        (f"W{k}", "TG-z", y, "pre", 10 + k + rng.normal(0, 2))
        for k in range(6)
        for y in range(2000, 2025)
    ]
    row = ptr.trend_table(wells_frame(rows)).iloc[0]
    assert abs(row["sen_slope_m_per_yr"]) < 0.05
    assert row["label"] == "No significant trend"
