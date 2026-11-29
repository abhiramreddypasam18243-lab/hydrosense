"""Feature table and leakage guard (AC-13)."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from hydrosense.pipeline import features as f


def tiny_inputs():
    """One district, water years 2013-2015, with levels, changes and climate windows."""
    levels = []
    for wy in (2012, 2013, 2014, 2015):
        levels += [
            ("TG-a", wy, "post", 8.0 + wy - 2012),  # Nov
            ("TG-a", wy, "jan", 9.0 + wy - 2012),
            ("TG-a", wy, "pre", 11.0 + wy - 2012),  # May of wy+1
            ("TG-a", wy, "aug", 7.0 + wy - 2012),
        ]
    levels = pd.DataFrame(levels, columns=["district_id", "water_year", "season", "median_depth_m"])
    levels["n_wells"] = 10
    changes = []
    for wy in (2013, 2014, 2015):
        changes += [
            ("TG-a", wy, "post", -2.0, 10, 11.0 + wy - 1 - 2012),
            ("TG-a", wy, "pre", 3.0, 10, 8.0 + wy - 2012),
        ]
    changes = pd.DataFrame(
        changes,
        columns=[
            "district_id",
            "water_year",
            "season",
            "paired_change_m",
            "n_paired",
            "prev_median_depth_m",
        ],
    )
    clim = []
    for wy in range(2011, 2016):
        for window, rain in (("monsoon", 600.0 + wy), ("rabi", 80.0)):
            clim.append(("TG-a", wy, window, "rain", rain, 600.0, 2.0, None))
            clim.append(("TG-a", wy, window, "tmax", 33.0, 32.5, None, 0.5))
            clim.append(("TG-a", wy, window, "tmin", 21.0, 20.0, None, 1.0))
    clim = pd.DataFrame(
        clim,
        columns=[
            "district_id",
            "water_year",
            "window",
            "variable",
            "value",
            "normal",
            "anomaly_pct",
            "anomaly_c",
        ],
    )
    centroids = pd.DataFrame({"district_id": ["TG-a"], "lat": [17.5], "lon": [78.5]})
    return levels, changes, clim, centroids


def test_reading_and_prediction_dates():
    assert f.reading_date(2015, "post") == dt.date(2015, 11, 15)
    assert f.reading_date(2015, "pre") == dt.date(2016, 5, 15)
    assert f.reading_date(2015, "jan") == dt.date(2016, 1, 15)
    assert f.reading_date(2015, "aug") == dt.date(2015, 8, 15)
    assert f.prediction_date(2015, "post") == dt.date(2015, 5, 15)  # last reading: May 2015
    assert f.prediction_date(2015, "pre") == dt.date(2015, 11, 15)  # last reading: Nov 2015


def test_feature_values_for_one_row():
    table = f.build_features(*tiny_inputs())
    row = table.set_index(["district_id", "water_year", "season"]).loc[("TG-a", 2015, "post")]
    assert row["last_depth_m"] == 13.0  # pre of water year 2014 = May 2015
    assert row["depth_same_season_last_year_m"] == 10.0  # post of 2014
    assert row["change_last_year_m"] == -2.0
    assert row["offseason_depth_m"] == 11.0  # Jan 2015 = jan of water year 2014
    assert row["window_rain_mm"] == 600.0 + 2015
    assert row["prev_window_rain_anomaly_pct"] == 2.0  # rabi 2014
    assert row["window_tmax_anomaly_c"] == 0.5
    assert row["season_is_post"] == 1
    assert row["target_change_m"] == -2.0
    # Long-term mean of earlier post levels only (2012, 2013, 2014): 8, 9, 10 -> 9.
    assert row["longterm_mean_depth_m"] == 9.0


def test_pre_row_uses_august_not_january():
    table = f.build_features(*tiny_inputs())
    row = table.set_index(["district_id", "water_year", "season"]).loc[("TG-a", 2015, "pre")]
    assert row["last_depth_m"] == 11.0  # post 2015 = Nov 2015
    assert row["offseason_depth_m"] == 10.0  # Aug 2015 (before the Nov-Apr window)
    assert row["prev_window_rain_anomaly_pct"] == 2.0  # monsoon 2015, ended 31 Oct


def test_ac_13_guard_passes_on_real_builder():
    table = f.build_features(*tiny_inputs())
    f.check_leakage(table)  # does not raise


def test_ac_13_guard_catches_a_planted_leak():
    table = f.build_features(*tiny_inputs())
    # Plant a leak: the August reading (inside the June-October window) used for the Nov target.
    table["aug_depth_m"] = 1.0
    table["aug_depth_m__asof"] = [f.reading_date(wy, "aug") for wy in table["water_year"]]
    with pytest.raises(f.LeakageError, match="aug_depth_m"):
        f.check_leakage(table)


def test_ac_13_scenario_inputs_are_exempt_but_declared():
    assert "window_rain_mm" in f.SCENARIO_FEATURES
    assert "window_tmax_anomaly_c" in f.SCENARIO_FEATURES
    assert "last_depth_m" not in f.SCENARIO_FEATURES
    table = f.build_features(*tiny_inputs())
    assert all(f"{c}__asof" in table.columns for c in f.FEATURES if c not in f.SCENARIO_FEATURES)


def test_missing_history_is_nan_not_zero():
    levels, changes, clim, cents = tiny_inputs()
    table = f.build_features(levels, changes, clim, cents)
    first = table.set_index(["district_id", "water_year", "season"]).loc[("TG-a", 2013, "post")]
    assert np.isnan(first["change_last_year_m"])  # no 2012 change
