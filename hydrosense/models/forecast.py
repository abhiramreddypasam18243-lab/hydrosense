"""Next-season predictions for every district under rainfall scenarios (spec 7.1, 8, AC-22).

The next target is the reading after the latest one in the data (latest November -> next May;
latest May -> next November). Rainfall inside the window is unknown, so it is a scenario:
the 1991-2020 normal ("baseline"), 20% less or 20% more; temperature stays at normal.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from hydrosense.domain import classes
from hydrosense.models import district
from hydrosense.pipeline import features as feat
from hydrosense.pipeline.climate import BASE_PERIOD

SCENARIOS = {"baseline": 0.0, "minus20": -0.2, "plus20": 0.2}
MIN_WELLS_LAST = 3
NEXT = {
    "post": ("pre", 0),
    "pre": ("post", 1),
}  # after Nov (post y) comes May (pre y); after May, Nov y+1


def next_target(levels: pd.DataFrame) -> tuple[int, str]:
    lv = levels[levels["season"].isin(["pre", "post"])]
    dates = [feat.reading_date(wy, s) for wy, s in zip(lv["water_year"], lv["season"], strict=True)]
    i = int(np.argmax(dates))
    wy, season = int(lv["water_year"].iloc[i]), lv["season"].iloc[i]
    nxt, offset = NEXT[season]
    return wy + offset, nxt


def scenario_rows(
    levels: pd.DataFrame,
    changes: pd.DataFrame,
    climate_windows: pd.DataFrame,
    centroids: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """Feature rows for the next target (one per district with a recent reading)."""
    wy, season = next_target(levels)
    prev_season, prev_off = feat.PREVIOUS_READING[season]
    last = levels[(levels.water_year == wy + prev_off) & (levels.season == prev_season)]
    last = last[last["n_wells"] >= MIN_WELLS_LAST].set_index("district_id")["median_depth_m"]
    new = pd.DataFrame(
        {
            "district_id": last.index,
            "water_year": wy,
            "season": season,
            "paired_change_m": np.nan,
            "n_paired": 0,
            "prev_median_depth_m": last.to_numpy(),
        }
    )
    history = changes[~((changes.water_year == wy) & (changes.season == season))]
    table = feat.build_features(levels, pd.concat([history, new]), climate_windows, centroids)
    table = table[(table.water_year == wy) & (table.season == season)].reset_index(drop=True)
    table["rain_normal_mm"] = rain_normals(table, climate_windows)
    missing = sorted(set(centroids["district_id"]) - set(table["district_id"]))
    return table, missing


def rain_normals(table: pd.DataFrame, climate_windows: pd.DataFrame) -> np.ndarray:
    """The 1991-2020 normal rainfall of each row's window (monsoon for November, rabi for May)."""
    window = np.where(table["season"] == "post", "monsoon", "rabi")
    normals = (
        climate_windows[climate_windows["variable"] == "rain"]
        .groupby(["district_id", "window"])["normal"]
        .first()
    )
    return np.array(
        [normals.get((d, w), np.nan) for d, w in zip(table["district_id"], window, strict=True)]
    )


def apply_scenario(table: pd.DataFrame, rain_change, tmax_c=0.0, tmin_c=None) -> pd.DataFrame:
    """Window rainfall = normal x (1 + change); temperature anomalies set to the scenario's.
    Each argument may be one number or one value per row (after clamping)."""
    tmin_c = tmax_c if tmin_c is None else tmin_c
    change = np.asarray(rain_change, dtype=float)
    return table.assign(
        window_rain_mm=table["rain_normal_mm"].to_numpy() * (1 + change),
        window_rain_anomaly_pct=100 * change,
        window_tmax_anomaly_c=np.asarray(tmax_c, dtype=float),
        window_tmin_anomaly_c=np.asarray(tmin_c, dtype=float),
    )


def base_changes(changes: pd.DataFrame) -> pd.DataFrame:
    """Each district's paired-well changes in the base period: the reference for the class."""
    base = changes[changes["water_year"].between(*BASE_PERIOD)]
    return base[["district_id", "season", "water_year", "paired_change_m"]].reset_index(drop=True)


def predict_rows(model: district.QuantileModel, rows: pd.DataFrame, base: pd.DataFrame) -> list:
    """Quantiles, stress class and key factors for each scenario row."""
    # D-22: the class compares the predicted seasonal CHANGE with the district's own history of
    # paired-well changes for that season (network-robust); the depth history mixes old dug
    # wells with newer, deeper telemetry borewells.
    pred = district.predict(model, rows)
    contrib = district.contributions(model, rows)
    out = []
    for i, r in rows.iterrows():
        history = base[(base.district_id == r.district_id) & (base.season == r.season)]
        stress = classes.classify(float(pred.loc[i, "q50"]), history["paired_change_m"].tolist())
        out.append(
            {
                "district_id": r.district_id,
                "water_year": r.water_year,
                "season": r.season,
                "last_depth_m": r.last_depth_m,
                "window_rain_mm": r.window_rain_mm,
                "window_rain_anomaly_pct": r.window_rain_anomaly_pct,
                **pred.loc[i].to_dict(),
                "pss_percentile": stress.percentile,
                "pss_class": stress.label,
                "top_factors": json.dumps(district.top_factors(contrib.loc[i], r)),
            }
        )
    return out


def forecast(
    model: district.QuantileModel,
    levels: pd.DataFrame,
    changes: pd.DataFrame,
    climate_windows: pd.DataFrame,
    centroids: pd.DataFrame,
) -> pd.DataFrame:
    table, missing = scenario_rows(levels, changes, climate_windows, centroids)
    wy, season = next_target(levels)
    base = base_changes(changes)
    out = []
    for name, change in SCENARIOS.items():
        for row in predict_rows(model, apply_scenario(table, change), base):
            head = {"district_id": row["district_id"], "water_year": wy, "season": season}
            out.append({**head, "scenario": name, **row, **head})
        for d in missing:
            out.append(
                {
                    "district_id": d,
                    "water_year": wy,
                    "season": season,
                    "scenario": name,
                    "pss_class": "Insufficient data",
                    "top_factors": "[]",
                }
            )
    return pd.DataFrame(out)
