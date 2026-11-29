"""Next-season predictions under rainfall scenarios (AC-22) with stress classes (AC-19)."""

import json

import numpy as np
import pandas as pd

from hydrosense.models import district as m
from hydrosense.models import forecast as fc
from tests.test_model import synthetic_table


def inputs():
    years = range(1995, 2026)
    levels = []
    for d, base in (("TG-a", 8.0), ("TG-b", 15.0), ("AP-c", 5.0)):
        for wy in years:
            for season, off in (("post", 0.0), ("pre", 2.0)):
                if d == "AP-c" and wy == 2025:
                    continue  # no recent reading: insufficient data
                levels.append((d, wy, season, base + off + 0.05 * (wy - 1995), 10))
    levels = pd.DataFrame(
        levels, columns=["district_id", "water_year", "season", "median_depth_m", "n_wells"]
    )
    levels = levels[~((levels.water_year == 2025) & (levels.season == "pre"))]  # May 2026 unseen
    changes = pd.DataFrame(
        [
            (d, wy, s, -2.0 if s == "post" else 2.0, 10, 9.0)
            for d in ("TG-a", "TG-b", "AP-c")
            for wy in range(1996, 2025)
            for s in ("post", "pre")
        ],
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
    for d in ("TG-a", "TG-b", "AP-c"):
        for wy in range(1994, 2026):
            for window, normal in (("monsoon", 700.0), ("rabi", 90.0)):
                clim.append((d, wy, window, "rain", normal, normal, 0.0, None))
                clim.append((d, wy, window, "tmax", 33.0, 33.0, None, 0.0))
                clim.append((d, wy, window, "tmin", 21.0, 21.0, None, 0.0))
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
    cents = pd.DataFrame(
        {
            "district_id": ["TG-a", "TG-b", "AP-c"],
            "lat": [17.0, 18.0, 15.0],
            "lon": [78.0, 79.0, 80.0],
        }
    )
    return levels, changes, clim, cents


def test_next_target_follows_the_latest_reading():
    levels, *_ = inputs()
    assert fc.next_target(levels) == (2025, "pre")  # latest reading Nov 2025 -> May 2026


def test_ac_22_every_district_gets_three_scenarios_or_insufficient_data():
    model = m.train(synthetic_table())
    out = fc.forecast(model, *inputs())
    assert set(out["scenario"]) == {"baseline", "minus20", "plus20"}
    for d in ("TG-a", "TG-b"):
        rows = out[out.district_id == d].set_index("scenario")
        assert rows["level_q50"].notna().all()
        assert (rows["water_year"] == 2025).all() and (rows["season"] == "pre").all()
        # Less rain is never shallower: plus20 <= baseline <= minus20.
        assert rows.loc["plus20", "level_q50"] <= rows.loc["baseline", "level_q50"] + 1e-9
        assert rows.loc["baseline", "level_q50"] <= rows.loc["minus20", "level_q50"] + 1e-9
        assert len(json.loads(rows.loc["baseline", "top_factors"])) == 3
        assert rows.loc["baseline", "last_depth_m"] == levels_at(d, 2025, "post")
    c = out[out.district_id == "AP-c"]
    assert (c["pss_class"] == "Insufficient data").all() and c["level_q50"].isna().all()


def levels_at(d, wy, season):
    levels, *_ = inputs()
    row = levels[(levels.district_id == d) & (levels.water_year == wy) & (levels.season == season)]
    return float(row["median_depth_m"].iloc[0])


def test_scenario_rainfall_uses_the_normal():
    model = m.train(synthetic_table())
    out = fc.forecast(model, *inputs()).set_index(["district_id", "scenario"])
    assert out.loc[("TG-a", "baseline"), "window_rain_mm"] == 90.0  # rabi normal
    assert np.isclose(out.loc[("TG-a", "minus20"), "window_rain_mm"], 72.0)
    assert out.loc[("TG-a", "minus20"), "window_rain_anomaly_pct"] == -20.0


def test_ac_19_d22_class_compares_change_with_past_changes():
    # History of May changes 1..20 m (one per year 1996-2015). A predicted change of 17.5 m is
    # above 17 of the 20 values -> 85th percentile -> "High".
    from hydrosense.domain import classes

    history = [float(v) for v in range(1, 21)]
    stress = classes.classify(17.5, history)
    assert stress.percentile == 85.0 and stress.label == "High"


def test_classes_use_the_districts_own_base_period_history():
    model = m.train(synthetic_table())
    out = fc.forecast(model, *inputs())
    row = out[(out.district_id == "TG-a") & (out.scenario == "baseline")].iloc[0]
    assert row["pss_class"] in {"Normal", "Moderate", "High", "Severe"}
    assert 0.0 <= row["pss_percentile"] <= 100.0
