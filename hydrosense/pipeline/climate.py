"""Gridded weather -> districts and seasonal windows (spec sections 3 and 5, AC-04, AC-10).

Windows follow the targets: "monsoon" (June-October of water year y) leads to the November
reading; "rabi" (November y - April y+1) leads to the next May reading.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:
    import geopandas as gpd

WINDOWS = {"monsoon": ((6, 1), (10, 31), 0), "rabi": ((11, 1), (4, 30), 1)}
BASE_PERIOD = (1991, 2020)  # suggested in spec section 22 (WMO standard normal)


def window_dates(water_year: int, window: str) -> tuple[dt.date, dt.date]:
    (m0, d0), (m1, d1), end_offset = WINDOWS[window]
    return dt.date(water_year, m0, d0), dt.date(water_year + end_offset, m1, d1)


def grid_weights(
    districts: gpd.GeoDataFrame, lats: np.ndarray, lons: np.ndarray, step: float
) -> np.ndarray:
    """Weight of every grid cell for every district: overlap area / district area.

    Returns an array (district, lat * lon) in the order of ``districts`` rows; cells are
    flattened row by row (lat-major), like ``data.reshape(days, -1)``.
    """
    # Pipeline-only packages, imported here so the app (which needs this module's window dates
    # and base period through the model) runs without them.
    import geopandas as gpd
    from shapely.geometry import box

    from hydrosense.pipeline.boundaries import EQUAL_AREA_CRS

    half = step / 2
    cells = gpd.GeoDataFrame(
        {"cell": np.arange(len(lats) * len(lons))},
        geometry=[box(lo - half, la - half, lo + half, la + half) for la in lats for lo in lons],
        crs="EPSG:4326",
    ).to_crs(EQUAL_AREA_CRS)
    d = districts.reset_index(drop=True).to_crs(EQUAL_AREA_CRS)
    d["row"] = np.arange(len(d))
    weights = np.zeros((len(d), len(cells)))
    pieces = gpd.overlay(d[["row", "geometry"]], cells, how="intersection", keep_geom_type=True)
    area = d.geometry.area.to_numpy()
    for row, cell, a in zip(pieces["row"], pieces["cell"], pieces.geometry.area, strict=True):
        weights[row, cell] += a / area[row]
    return weights


def district_daily(daily: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Area-weighted district means for each day; missing cells are left out and the remaining
    weights renormalised. ``daily`` is (day, lat, lon); returns (day, district)."""
    x = daily.reshape(daily.shape[0], -1)
    valid = ~np.isnan(x)
    num = np.where(valid, x, 0.0) @ weights.T
    den = valid.astype(float) @ weights.T
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    out[den <= 1e-9] = np.nan
    return out


def window_totals(daily: pd.DataFrame, how: str = "sum") -> pd.DataFrame:
    """Sum (rain) or mean (temperature) over each complete window, per district column."""
    rows = []
    first, last = daily.index.min().date(), daily.index.max().date()
    for wy in range(first.year - 1, last.year + 1):
        for window in WINDOWS:
            start, end = window_dates(wy, window)
            if start < first or end > last:
                continue
            part = daily.loc[str(start) : str(end)]
            expected = (end - start).days + 1
            for district in daily.columns:
                s = part[district]
                complete = s.notna().sum() == expected
                value = (s.sum() if how == "sum" else s.mean()) if complete else np.nan
                rows.append((district, wy, window, value))
    return pd.DataFrame(rows, columns=["district_id", "water_year", "window", "value"])


def round_half_away(x: float) -> int:
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def imd_category(anomaly_pct: float) -> str:
    """IMD rainfall category from the anomaly rounded to whole percent (spec section 3)."""
    a = round_half_away(anomaly_pct)
    if a <= -100:
        return "No rain"
    if a <= -60:
        return "Large deficient"
    if a <= -20:
        return "Deficient"
    if a < 20:
        return "Normal"
    if a < 60:
        return "Excess"
    return "Large excess"


def add_anomalies(df: pd.DataFrame, base: tuple[int, int] = BASE_PERIOD) -> pd.DataFrame:
    """Add the base-period normal, anomaly (%) and IMD category to window totals."""
    in_base = df["water_year"].between(*base)
    normals = (
        df[in_base]
        .groupby(["district_id", "window"])["value"]
        .mean()
        .rename("normal")
        .reset_index()
    )
    out = df.merge(normals, on=["district_id", "window"], how="left")
    out["anomaly_pct"] = (out["value"] - out["normal"]) / out["normal"] * 100
    out["imd_category"] = [imd_category(a) if pd.notna(a) else None for a in out["anomaly_pct"]]
    return out
