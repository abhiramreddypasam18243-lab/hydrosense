"""District groundwater levels and the paired-well change target (AC-07, AC-08)."""

import numpy as np
import pandas as pd
import pytest

from hydrosense.pipeline import aggregate as agg


def readings(rows):
    df = pd.DataFrame(rows, columns=["station_code", "district_id", "year", "month", "depth_m"])
    df["outlier"] = False
    return df


def test_ac_07_paired_change_ignores_a_new_deep_well():
    # May 2015: A 10, B 12, C 14. Nov 2015: A 8, B 10, C 12 and a new deep well D at 40 m.
    # Medians: May 12, Nov 11 -> the level difference says -1 m, but every well rose 2 m.
    df = readings(
        [
            ("A", "TG-x", 2015, 5, 10.0),
            ("B", "TG-x", 2015, 5, 12.0),
            ("C", "TG-x", 2015, 5, 14.0),
            ("A", "TG-x", 2015, 11, 8.0),
            ("B", "TG-x", 2015, 11, 10.0),
            ("C", "TG-x", 2015, 11, 12.0),
            ("D", "TG-x", 2015, 11, 40.0),
        ]
    )
    levels = agg.district_levels(df).set_index(["district_id", "water_year", "season"])
    assert levels.loc[("TG-x", 2014, "pre"), "median_depth_m"] == 12.0
    assert levels.loc[("TG-x", 2015, "post"), "median_depth_m"] == 11.0
    assert levels.loc[("TG-x", 2015, "post"), "n_wells"] == 4

    changes = agg.paired_changes(df).set_index(["district_id", "water_year", "season"])
    row = changes.loc[("TG-x", 2015, "post")]
    assert row["paired_change_m"] == -2.0
    assert row["n_paired"] == 3
    assert row["prev_median_depth_m"] == 12.0


def test_pre_monsoon_change_runs_from_november_to_next_may():
    df = readings(
        [(s, "AP-y", 2015, 11, d) for s, d in [("A", 5.0), ("B", 6.0), ("C", 7.0)]]
        + [(s, "AP-y", 2016, 5, d) for s, d in [("A", 9.0), ("B", 9.5), ("C", 11.0)]]
    )
    changes = agg.paired_changes(df).set_index(["district_id", "water_year", "season"])
    # Changes 4.0, 3.5, 4.0 -> median 4.0, stored under water year 2015, season "pre".
    assert changes.loc[("AP-y", 2015, "pre"), "paired_change_m"] == 4.0


def test_ac_08_fewer_than_3_paired_wells_gives_no_target():
    df = readings(
        [
            ("A", "TG-z", 2015, 5, 10.0),
            ("B", "TG-z", 2015, 5, 12.0),
            ("C", "TG-z", 2015, 5, 9.0),
            ("A", "TG-z", 2015, 11, 8.0),
            ("B", "TG-z", 2015, 11, 10.0),
        ]
    )
    changes = agg.paired_changes(df).set_index(["district_id", "water_year", "season"])
    row = changes.loc[("TG-z", 2015, "post")]
    assert row["n_paired"] == 2
    assert np.isnan(row["paired_change_m"])


def test_outliers_are_excluded():
    df = readings(
        [
            ("A", "TG-x", 2015, 5, 10.0),
            ("B", "TG-x", 2015, 5, 12.0),
            ("C", "TG-x", 2015, 5, 14.0),
            ("A", "TG-x", 2015, 11, 8.0),
            ("B", "TG-x", 2015, 11, 10.0),
            ("C", "TG-x", 2015, 11, 99.0),
        ]
    )
    df.loc[5, "outlier"] = True
    levels = agg.district_levels(df).set_index(["district_id", "water_year", "season"])
    assert levels.loc[("TG-x", 2015, "post"), "median_depth_m"] == pytest.approx(9.0)
    changes = agg.paired_changes(df).set_index(["district_id", "water_year", "season"])
    assert changes.loc[("TG-x", 2015, "post"), "n_paired"] == 2  # C's pair lost its outlier
