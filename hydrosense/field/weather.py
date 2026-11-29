"""NASA POWER daily point weather for the field planner (spec D-12, AC-38, AC-39).

Checked 2026-11-29: no API key; community=AG gives temperature (°C), relative humidity (%),
wind at 2 m (m/s), solar radiation (MJ m-2 day-1) and corrected rainfall (mm/day); -999 marks
missing values; the response carries the point's elevation.
"""

from __future__ import annotations

import datetime as dt
import json
import time
import urllib.request
from collections.abc import Callable
from urllib.parse import urlencode

import numpy as np
import pandas as pd

BASE = "https://power.larc.nasa.gov/api/temporal/daily/point"
PARAMS = {
    "T2M_MAX": "tmax",
    "T2M_MIN": "tmin",
    "RH2M": "rh_mean",
    "WS2M": "u2",
    "ALLSKY_SFC_SW_DWN": "rs",
    "PRECTOTCORR": "rain",
}
FILL = -999.0
CACHE_TTL_S = 24 * 3600  # initial (AC-39)
USER_AGENT = "HydroSense/0.1 (student project)"


class WeatherUnavailable(RuntimeError):
    pass


def build_url(lat: float, lon: float, start: dt.date, end: dt.date) -> str:
    query = {
        "parameters": ",".join(PARAMS),
        "community": "AG",
        "longitude": round(lon, 4),
        "latitude": round(lat, 4),
        "start": start.strftime("%Y%m%d"),
        "end": end.strftime("%Y%m%d"),
        "format": "JSON",
    }
    return BASE + "?" + urlencode(query)


def parse_power(payload: dict) -> tuple[pd.DataFrame, float]:
    params = payload["properties"]["parameter"]
    df = pd.DataFrame({PARAMS[k]: pd.Series(v, dtype=float) for k, v in params.items()})
    df = df[[c for c in PARAMS.values() if c in df.columns]]
    df.index = pd.to_datetime(df.index, format="%Y%m%d")
    df = df.mask(df <= FILL + 0.5, np.nan).sort_index()
    coords = payload.get("geometry", {}).get("coordinates", [None, None, None])
    elevation = float(coords[2]) if len(coords) > 2 and coords[2] is not None else np.nan
    return df, elevation


def http_get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


class TTLCache:
    """A small in-memory cache whose entries expire after ``ttl_s`` seconds."""

    def __init__(self, ttl_s: float = CACHE_TTL_S, clock: Callable[[], float] = time.time):
        self.ttl_s, self.clock, self._data = ttl_s, clock, {}

    def get(self, key):
        hit = self._data.get(key)
        if hit is None or self.clock() - hit[0] > self.ttl_s:
            return None
        return hit[1]

    def put(self, key, value) -> None:
        self._data[key] = (self.clock(), value)


DEFAULT_CACHE = TTLCache()


def cache_key(lat: float, lon: float, start: dt.date, end: dt.date) -> tuple:
    """One cache entry per 0.1° cell (about 11 km; POWER's grid is about 50 km) and date range."""
    return (round(lat, 1), round(lon, 1), start.isoformat(), end.isoformat())


def fetch_daily(
    lat: float,
    lon: float,
    start: dt.date,
    end: dt.date,
    *,
    get: Callable[[str], dict] = http_get_json,
    cache: TTLCache = DEFAULT_CACHE,
    retries: int = 1,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[pd.DataFrame, float]:
    """Daily weather for a point; retried once, then WeatherUnavailable (the caller falls back
    to climatology and says so)."""
    key = cache_key(lat, lon, start, end)
    cached = cache.get(key)
    if cached is not None:
        return cached
    url = build_url(round(lat, 1), round(lon, 1), start, end)
    for attempt in range(retries + 1):
        try:
            result = parse_power(get(url))
            cache.put(key, result)
            return result
        except (OSError, ValueError, KeyError) as err:
            if attempt == retries:
                raise WeatherUnavailable(str(err)) from err
            sleep(2)
    raise WeatherUnavailable("unreachable")  # pragma: no cover
