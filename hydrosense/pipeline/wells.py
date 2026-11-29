"""CGWB well readings: parse raw India-WRIS files, reduce to one value per well and benchmark
month, place wells in districts by coordinates, and flag outliers (spec section 6, AC-05, AC-06).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

SEASON_OF_MONTH = {11: "post", 1: "jan", 5: "pre", 8: "aug"}
MAD_FACTOR = 5.0  # initial (spec section 6)
MIN_MAD_M = 0.1  # floor so a well that repeats one value does not flag tiny changes
MIN_READINGS_FOR_OUTLIERS = 5
DEPTH_RANGE_M = (-10.0, 200.0)  # initial: flowing wells sit slightly above ground; 200 m is deep


def parse_records(records: list[dict]) -> pd.DataFrame:
    """Raw API records -> one row per (station, time) with a numeric depth."""
    df = pd.DataFrame.from_records(records)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "station_code",
                "lat",
                "lon",
                "time",
                "depth_m",
                "mode",
                "well_type",
                "well_depth_m",
                "aquifer",
                "api_district",
            ]
        )
    out = pd.DataFrame(
        {
            "station_code": df["stationCode"].astype(str),
            "lat": pd.to_numeric(df["latitude"], errors="coerce"),
            "lon": pd.to_numeric(df["longitude"], errors="coerce"),
            "time": pd.to_datetime(df["dataTime"], errors="coerce"),
            "depth_m": pd.to_numeric(df["dataValue"], errors="coerce"),
            "mode": df.get("dataAcquisitionMode", pd.Series(dtype=str)),
            "well_type": df.get("wellType", pd.Series(dtype=str)),
            "well_depth_m": pd.to_numeric(df.get("wellDepth"), errors="coerce"),
            "aquifer": df.get("wellAquiferType", pd.Series(dtype=str)),
            "api_district": df.get("district", pd.Series(dtype=str)),
        }
    )
    # Telemetric stations report depth below ground as a negative number (checked 2026-11-29:
    # 98.7% of telemetric readings are negative, median -7.3 m; manual readings 0.3%, median
    # +4.5 m), so their sign is flipped to the manual convention (positive = below ground).
    telemetric = out["mode"] == "Telemetric"
    out.loc[telemetric, "depth_m"] = -out.loc[telemetric, "depth_m"]
    out = out.dropna(subset=["depth_m", "time"])
    out = out.drop_duplicates(subset=["station_code", "time"]).reset_index(drop=True)
    return out


def load_raw_dir(folder: Path) -> pd.DataFrame:
    """All raw window files under ``folder`` (duplicates across district names removed)."""
    records: list[dict] = []
    for path in sorted(Path(folder).rglob("*.json.gz")):
        records.extend(json.loads(gzip.decompress(path.read_bytes())).get("data") or [])
    return parse_records(records)


def monthly(readings: pd.DataFrame) -> pd.DataFrame:
    """One value per well and month: the median of that month's readings (telemetry can have
    hundreds; manual wells have one)."""
    df = readings.assign(year=readings["time"].dt.year, month=readings["time"].dt.month)
    df = df[df["month"].isin(SEASON_OF_MONTH)]
    grouped = df.groupby(["station_code", "year", "month"], sort=True)
    out = grouped.agg(
        depth_m=("depth_m", "median"),
        n_raw=("depth_m", "size"),
        lat=("lat", "median"),
        lon=("lon", "median"),
        well_type=("well_type", "first"),
        aquifer=("aquifer", "first"),
        api_district=("api_district", "first"),
    ).reset_index()
    manual = grouped["mode"].agg(lambda m: "Manual" if (m == "Manual").any() else "Telemetric")
    out["mode"] = manual.to_numpy()
    return out


def assign_districts(
    monthly_df: pd.DataFrame, districts: gpd.GeoDataFrame
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Place each well in the district polygon that contains it; drop wells outside all of them.

    Each well's location is the median of its reported coordinates.
    """
    stations = monthly_df.groupby("station_code")[["lat", "lon"]].median().reset_index()
    points = gpd.GeoDataFrame(
        stations, geometry=gpd.points_from_xy(stations["lon"], stations["lat"]), crs="EPSG:4326"
    )
    joined = gpd.sjoin(
        points, districts[["district_id", "geometry"]], how="inner", predicate="within"
    )
    joined = joined.drop_duplicates("station_code")
    placed = monthly_df.merge(joined[["station_code", "district_id"]], on="station_code")
    report = {
        "stations_in": int(len(stations)),
        "stations_placed": int(joined["station_code"].nunique()),
        "stations_outside": int(len(stations) - joined["station_code"].nunique()),
    }
    return placed, report


def flag_outliers(df: pd.DataFrame) -> pd.DataFrame:
    """Flag readings more than 5 MADs from the well's own median (wells with >= 5 readings),
    and any reading outside the physically possible range."""

    def per_well(depths: pd.Series) -> pd.Series:
        if depths.notna().sum() < MIN_READINGS_FOR_OUTLIERS:
            return pd.Series(False, index=depths.index)
        med = depths.median()
        mad = max((depths - med).abs().median(), MIN_MAD_M)
        return (depths - med).abs() > MAD_FACTOR * mad

    out = df.copy()
    by_mad = out.groupby("station_code", group_keys=False)["depth_m"].apply(per_well).astype(bool)
    impossible = ~out["depth_m"].between(*DEPTH_RANGE_M)
    out["outlier"] = by_mad | impossible
    return out


def water_year_season(year: int, month: int) -> tuple[int, str]:
    """Water year y runs June y to May y+1: Aug y and Nov y belong to y; Jan and May y+1 too."""
    if month not in SEASON_OF_MONTH:
        raise ValueError(f"month {month} is not a benchmark month")
    return (year if month >= 6 else year - 1), SEASON_OF_MONTH[month]


def add_water_year(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["water_year"] = np.where(out["month"] >= 6, out["year"], out["year"] - 1)
    out["season"] = out["month"].map(SEASON_OF_MONTH)
    return out
