"""NASA POWER client: parsing, 24-hour cache, retry and failure signal (AC-38, AC-39)."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from hydrosense.field import weather as w
from hydrosense.pipeline import power


def payload(days=("20251101", "20251102"), elevation=556.6):
    values = {
        "T2M_MAX": [28.19, 28.97],
        "T2M_MIN": [20.28, 21.1],
        "RH2M": [83.1, 89.17],
        "WS2M": [1.63, 2.32],
        "ALLSKY_SFC_SW_DWN": [17.06, -999.0],
        "PRECTOTCORR": [0.05, 1.58],
    }
    return {
        "geometry": {"type": "Point", "coordinates": [78.1, 17.05, elevation]},
        "properties": {
            "parameter": {k: dict(zip(days, v, strict=True)) for k, v in values.items()}
        },
    }


def test_parse_maps_names_units_and_missing_values():
    df, elevation = w.parse_power(payload())
    assert elevation == 556.6
    assert list(df.columns) == ["tmax", "tmin", "rh_mean", "u2", "rs", "rain"]
    assert df.index[0] == pd.Timestamp("2025-11-01")
    assert df.loc["2025-11-01", "rs"] == 17.06
    assert np.isnan(df.loc["2025-11-02", "rs"])  # -999 fill value -> missing


def test_url_has_the_agroclimatology_community_and_dates():
    url = w.build_url(17.05, 78.1, dt.date(2025, 11, 1), dt.date(2025, 11, 5))
    assert "community=AG" in url and "start=20251101" in url and "end=20251105" in url
    assert "latitude=17.05" in url and "longitude=78.1" in url


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_ac_39_cached_per_rounded_location_and_dates_for_24_hours():
    calls = []

    def get(url):
        calls.append(url)
        return payload()

    clock = Clock()
    cache = w.TTLCache(ttl_s=24 * 3600, clock=clock)
    start, end = dt.date(2025, 11, 1), dt.date(2025, 11, 2)
    w.fetch_daily(17.02, 78.104, start, end, get=get, cache=cache)
    w.fetch_daily(17.04, 78.096, start, end, get=get, cache=cache)  # same 0.1° cell: cached
    assert len(calls) == 1
    w.fetch_daily(17.25, 78.10, start, end, get=get, cache=cache)  # another cell
    assert len(calls) == 2
    clock.t += 24 * 3600 + 1  # expired
    w.fetch_daily(17.05, 78.10, start, end, get=get, cache=cache)
    assert len(calls) == 3


def test_ac_38_retries_once_then_signals_unavailable():
    attempts = []

    def flaky(url):
        attempts.append(url)
        if len(attempts) == 1:
            raise OSError("timeout")
        return payload()

    cache = w.TTLCache(clock=Clock())
    start, end = dt.date(2025, 11, 1), dt.date(2025, 11, 2)
    df, _ = w.fetch_daily(17.05, 78.1, start, end, get=flaky, cache=cache, sleep=lambda s: None)
    assert len(df) == 2 and len(attempts) == 2

    def down(url):
        raise OSError("connection refused")

    with pytest.raises(w.WeatherUnavailable):
        w.fetch_daily(
            15.0, 79.0, start, end, get=down, cache=w.TTLCache(clock=Clock()), sleep=lambda s: None
        )


def test_climatology_is_the_mean_for_each_calendar_day():
    days = ["20230101", "20240101", "20240229"]
    p = {
        "geometry": {"coordinates": [78.0, 17.0, 500.0]},
        "properties": {
            "parameter": {
                "T2M_MAX": dict(zip(days, [30.0, 32.0, 35.0], strict=True)),
                "T2M_MIN": dict(zip(days, [18.0, 20.0, 22.0], strict=True)),
                "RH2M": dict(zip(days, [60.0, 70.0, 50.0], strict=True)),
                "WS2M": dict(zip(days, [2.0, 3.0, 2.0], strict=True)),
                "ALLSKY_SFC_SW_DWN": dict(zip(days, [18.0, -999.0, 19.0], strict=True)),
                "PRECTOTCORR": dict(zip(days, [0.0, 4.0, 1.0], strict=True)),
            }
        },
    }
    df, elev = w.parse_power(p)
    clim = power.climatology(df).set_index(["month", "day"])
    assert clim.loc[(1, 1), "tmax"] == 31.0  # mean of 30 and 32
    assert clim.loc[(1, 1), "rs"] == 18.0  # the missing value is ignored
    assert clim.loc[(2, 29), "tmax"] == 35.0
