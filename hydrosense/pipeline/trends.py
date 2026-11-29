"""District groundwater trends (spec section 7.3, D-20).

The well network changes over time (median 7 wells per district in the 1990s, about 30 in
2022), so a trend on the yearly district median mixes different wells. A chain of yearly median
changes was tried first and drifted (Yadadri Bhuvanagiri: chain +0.38 m/yr against a per-well
median of -0.02 m/yr). The Regional Kendall test compares readings only within the same well,
using wells with at least 10 years of readings in the season.
"""

from __future__ import annotations

import pandas as pd

from hydrosense.domain import trends
from hydrosense.pipeline.wells import add_water_year

SEASONS = ("pre", "post")


def trend_table(wells_monthly: pd.DataFrame) -> pd.DataFrame:
    """Regional Kendall slope, p and label for every district and target season."""
    df = wells_monthly
    if "water_year" not in df or "season" not in df:
        df = add_water_year(df)
    df = df[~df["outlier"] & df["season"].isin(SEASONS)]
    rows = []
    for (district, season), g in df.groupby(["district_id", "season"], sort=True):
        series = [
            (w["water_year"].to_numpy(), w["depth_m"].to_numpy())
            for _, w in g.sort_values("water_year").groupby("station_code")
        ]
        r = trends.regional_trend(series)
        long_wells = (
            g.groupby("station_code")["water_year"].transform("nunique") >= trends.MIN_YEARS
        )
        years = g.loc[long_wells, "water_year"]
        rows.append(
            {
                "district_id": district,
                "season": season,
                "n_wells": r.n_wells,
                "n_years": int(years.nunique()),
                "first_year": int(years.min()) if len(years) else None,
                "last_year": int(years.max()) if len(years) else None,
                "sen_slope_m_per_yr": r.slope,
                "mk_p": r.p,
                "label": r.label,
            }
        )
    return pd.DataFrame(rows)
