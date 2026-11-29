"""Model feature table with a leakage guard (spec section 7.1, AC-13).

One row per district x water year x target season ("post" = November, "pre" = next May).
The prediction is made at the last reading before the window (May for "post", November for
"pre"). Every non-scenario feature carries ``<name>__asof``: the date of the newest information
it uses. The guard fails if any of those is after the prediction date. Scenario inputs (rainfall
and temperature inside the window) are the only exception, and they are declared.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from hydrosense.pipeline.climate import window_dates


class LeakageError(ValueError):
    pass


READING_MONTH = {"post": 11, "jan": 1, "pre": 5, "aug": 8}
# Target season -> (window, previous window, offset of previous window's water year,
#                   off-season reading before the window, its water-year offset)
TARGETS = {
    "post": ("monsoon", "rabi", -1, "jan", -1),
    "pre": ("rabi", "monsoon", 0, "aug", 0),
}
PREVIOUS_READING = {"post": ("pre", -1), "pre": ("post", 0)}

SCENARIO_FEATURES = [
    "window_rain_mm",
    "window_rain_anomaly_pct",
    "window_tmax_anomaly_c",
    "window_tmin_anomaly_c",
]
HISTORY_FEATURES = [
    "last_depth_m",
    "depth_same_season_last_year_m",
    "change_last_year_m",
    "offseason_depth_m",
    "prev_window_rain_anomaly_pct",
    "longterm_mean_depth_m",
    "lat",
    "lon",
    "season_is_post",
]
FEATURES = HISTORY_FEATURES + SCENARIO_FEATURES
STATIC = dt.date(1900, 1, 1)


def reading_date(water_year: int, season: str) -> dt.date:
    """Nominal date of a CGWB reading (mid-month)."""
    month = READING_MONTH[season]
    year = water_year if month >= 6 else water_year + 1
    return dt.date(year, month, 15)


def prediction_date(water_year: int, target: str) -> dt.date:
    prev_season, offset = PREVIOUS_READING[target]
    return reading_date(water_year + offset, prev_season)


def build_features(
    levels: pd.DataFrame,
    changes: pd.DataFrame,
    climate_windows: pd.DataFrame,
    centroids: pd.DataFrame,
) -> pd.DataFrame:
    """Join levels, changes and climate into the feature table (rows = change rows)."""
    lv = levels.set_index(["district_id", "water_year", "season"])["median_depth_m"]
    ch = changes.set_index(["district_id", "water_year", "season"])["paired_change_m"]
    cw = climate_windows.set_index(["district_id", "water_year", "window", "variable"])
    cents = centroids.set_index("district_id")

    def get(series, key):
        return series.get(key, np.nan)

    rows = []
    for r in changes.itertuples(index=False):
        d, wy, s = r.district_id, int(r.water_year), r.season
        window, prev_window, pw_off, offseason, os_off = TARGETS[s]
        prev_season, prev_off = PREVIOUS_READING[s]
        history = lv.xs((d, s), level=("district_id", "season"), drop_level=True)
        earlier = history[history.index < wy]
        row = {
            "district_id": d,
            "water_year": wy,
            "season": s,
            "prediction_date": prediction_date(wy, s),
            "target_date": reading_date(wy, s),
            "last_depth_m": r.prev_median_depth_m,
            "last_depth_m__asof": reading_date(wy + prev_off, prev_season),
            "depth_same_season_last_year_m": get(lv, (d, wy - 1, s)),
            "depth_same_season_last_year_m__asof": reading_date(wy - 1, s),
            "change_last_year_m": get(ch, (d, wy - 1, s)),
            "change_last_year_m__asof": reading_date(wy - 1, s),
            "offseason_depth_m": get(lv, (d, wy + os_off, offseason)),
            "offseason_depth_m__asof": reading_date(wy + os_off, offseason),
            "prev_window_rain_anomaly_pct": cw["anomaly_pct"].get(
                (d, wy + pw_off, prev_window, "rain"), np.nan
            ),
            "prev_window_rain_anomaly_pct__asof": window_dates(wy + pw_off, prev_window)[1],
            "longterm_mean_depth_m": earlier.mean() if len(earlier) else np.nan,
            "longterm_mean_depth_m__asof": reading_date(wy - 1, s),
            "lat": cents.loc[d, "lat"] if d in cents.index else np.nan,
            "lat__asof": STATIC,
            "lon": cents.loc[d, "lon"] if d in cents.index else np.nan,
            "lon__asof": STATIC,
            "season_is_post": int(s == "post"),
            "season_is_post__asof": STATIC,
            "window_rain_mm": cw["value"].get((d, wy, window, "rain"), np.nan),
            "window_rain_anomaly_pct": cw["anomaly_pct"].get((d, wy, window, "rain"), np.nan),
            "window_tmax_anomaly_c": cw["anomaly_c"].get((d, wy, window, "tmax"), np.nan),
            "window_tmin_anomaly_c": cw["anomaly_c"].get((d, wy, window, "tmin"), np.nan),
            "target_change_m": r.paired_change_m,
            "n_paired": r.n_paired,
        }
        rows.append(row)
    table = pd.DataFrame(rows)
    check_leakage(table)
    return table


def check_leakage(table: pd.DataFrame) -> None:
    """Fail if any non-scenario feature uses information from after the prediction date."""
    problems = []
    for col in table.columns:
        if not col.endswith("__asof"):
            continue
        feature = col[: -len("__asof")]
        if feature in SCENARIO_FEATURES:
            continue
        late = table[col].astype("object") > table["prediction_date"].astype("object")
        if late.any():
            example = table.loc[late.idxmax(), ["district_id", "water_year", "season"]].tolist()
            problems.append(f"{feature} ({int(late.sum())} rows, e.g. {example})")
    missing = [c for c in table.columns if c in HISTORY_FEATURES and f"{c}__asof" not in table]
    if missing:
        problems.append(f"features without an as-of date: {missing}")
    if problems:
        raise LeakageError("leakage: " + "; ".join(problems))
