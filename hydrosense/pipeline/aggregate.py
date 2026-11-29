"""District groundwater levels and the paired-well change target (spec sections 5 and 7.1).

Level: the median depth over a district's valid wells at a reading.
Change: for each well with readings at both ends of a window, the difference; the district change
is the median of those differences. A changing set of wells cannot fake a jump this way.
"""

from __future__ import annotations

import pandas as pd

from hydrosense.pipeline.wells import add_water_year

MIN_PAIRED_WELLS = 3  # initial (spec section 6)

# Target season -> (season of the previous reading, offset of its water year).
# post (Nov y) follows pre of water year y-1 (May y); pre (May y+1) follows post of y (Nov y).
PREVIOUS = {"post": ("pre", -1), "pre": ("post", 0)}


def _valid(df: pd.DataFrame) -> pd.DataFrame:
    return add_water_year(df[~df["outlier"]])


def district_levels(df: pd.DataFrame) -> pd.DataFrame:
    """Median depth and well count per district, water year and season."""
    v = _valid(df)
    out = (
        v.groupby(["district_id", "water_year", "season"])
        .agg(median_depth_m=("depth_m", "median"), n_wells=("station_code", "nunique"))
        .reset_index()
    )
    return out


def paired_changes(df: pd.DataFrame) -> pd.DataFrame:
    """Paired-well median change into each 'pre' and 'post' reading."""
    v = _valid(df)
    levels = district_levels(df).set_index(["district_id", "water_year", "season"])
    rows = []
    for target, (prev_season, offset) in PREVIOUS.items():
        cur = v[v["season"] == target][["district_id", "station_code", "water_year", "depth_m"]]
        prev = v[v["season"] == prev_season][
            ["district_id", "station_code", "water_year", "depth_m"]
        ]
        prev = prev.assign(water_year=prev["water_year"] - offset)
        pairs = cur.merge(
            prev, on=["district_id", "station_code", "water_year"], suffixes=("", "_prev")
        )
        pairs["change"] = pairs["depth_m"] - pairs["depth_m_prev"]
        g = pairs.groupby(["district_id", "water_year"])
        summary = g.agg(change=("change", "median"), n_paired=("station_code", "nunique"))
        for (district, wy), r in summary.iterrows():
            key_prev = (district, wy + offset, prev_season)
            prev_level = levels["median_depth_m"].get(key_prev, float("nan"))
            rows.append(
                {
                    "district_id": district,
                    "water_year": int(wy),
                    "season": target,
                    "paired_change_m": r["change"]
                    if r["n_paired"] >= MIN_PAIRED_WELLS
                    else float("nan"),
                    "n_paired": int(r["n_paired"]),
                    "prev_median_depth_m": prev_level,
                }
            )
    cols = [
        "district_id",
        "water_year",
        "season",
        "paired_change_m",
        "n_paired",
        "prev_median_depth_m",
    ]
    return pd.DataFrame(rows, columns=cols).sort_values(cols[:3]).reset_index(drop=True)
