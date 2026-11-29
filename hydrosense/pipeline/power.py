"""District daily weather climatology from NASA POWER (spec 5, D-23): used for the days of a
season that have not happened yet, and as the fallback when the weather service is down."""

from __future__ import annotations

import datetime as dt
import gzip
import json
from pathlib import Path

import pandas as pd

from hydrosense.field import weather
from hydrosense.pipeline.fetch import Source

YEARS = (2005, 2024)  # 20 years, initial (spec 5)
SOURCE = Source(
    dataset="nasa-power-district-daily",
    provider="NASA POWER (power.larc.nasa.gov), community AG",
    url=weather.BASE,
    licence="NASA POWER data are free to use; cite NASA Langley Research Center POWER Project",
    variables="daily Tmax, Tmin, RH2M, WS2M, all-sky shortwave, corrected rainfall",
    coverage=f"one point per district (representative point), {YEARS[0]}-{YEARS[1]}",
)


def fetch_districts(centroids: pd.DataFrame, raw_dir: Path, log=print) -> Path:
    out = raw_dir / "power"
    out.mkdir(parents=True, exist_ok=True)
    start, end = dt.date(YEARS[0], 1, 1), dt.date(YEARS[1], 12, 31)
    for r in centroids.itertuples():
        path = out / f"{r.district_id}.json.gz"
        if path.exists():
            continue
        url = weather.build_url(r.lat, r.lon, start, end)
        payload = weather.http_get_json(url, timeout=180)
        path.write_bytes(gzip.compress(json.dumps(payload).encode(), mtime=0))
        log(f"POWER {r.district_id}")
    return out


def climatology(daily: pd.DataFrame) -> pd.DataFrame:
    """Mean of each variable for each calendar day (missing values ignored)."""
    df = daily.copy()
    df["month"], df["day"] = df.index.month, df.index.day
    return df.groupby(["month", "day"]).mean(numeric_only=True).reset_index()


def build_climatology(raw_dir: Path) -> pd.DataFrame:
    frames = []
    for path in sorted((raw_dir / "power").glob("*.json.gz")):
        daily, elevation = weather.parse_power(json.loads(gzip.decompress(path.read_bytes())))
        clim = climatology(daily)
        clim.insert(0, "district_id", path.name.removesuffix(".json.gz"))
        clim["elevation_m"] = elevation
        frames.append(clim)
    return pd.concat(frames, ignore_index=True)
