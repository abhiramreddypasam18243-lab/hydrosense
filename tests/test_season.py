"""Field season: district lookup, observed + climatology weather, fallbacks, notices
(AC-35, AC-37, AC-38, AC-40) and the irrigated groundwater class."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from hydrosense.field import geo, season, weather
from tests.test_field_soil import grid as soil_grid

SQUARE = [[78.0, 17.0], [78.3, 17.0], [78.3, 17.3], [78.0, 17.3], [78.0, 17.0]]
HOLE = [[78.1, 17.1], [78.2, 17.1], [78.2, 17.2], [78.1, 17.2], [78.1, 17.1]]
GEO = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"district_id": "TG-x", "name": "X", "state": "Telangana"},
            "geometry": {"type": "Polygon", "coordinates": [SQUARE, HOLE]},
        },
        {
            "type": "Feature",
            "properties": {"district_id": "TG-m", "name": "M", "state": "Telangana"},
            "geometry": {
                "type": "MultiPolygon",
                "coordinates": [[[[79.0, 17.0], [79.2, 17.0], [79.2, 17.2], [79.0, 17.0]]]],
            },
        },
    ],
}


def climatology(rain=2.0):
    days = pd.date_range("2024-01-01", "2024-12-31")  # leap year: every calendar day
    return pd.DataFrame(
        {
            "district_id": "TG-x",
            "month": days.month,
            "day": days.day,
            "tmax": 33.0,
            "tmin": 22.0,
            "rh_mean": 60.0,
            "u2": 2.0,
            "rs": 20.0,
            "rain": rain,
            "elevation_m": 500.0,
        }
    )


def observed_fetch(rain=5.0, calls=None):
    def fetch(lat, lon, start, end, **_):
        if calls is not None:
            calls.append((start, end))
        days = pd.date_range(start, end)
        df = pd.DataFrame(
            {"tmax": 30.0, "tmin": 21.0, "rh_mean": 70.0, "u2": 1.5, "rs": 18.0, "rain": rain},
            index=days,
        )
        return df, 520.0

    return fetch


def request(**over):
    base = dict(
        lat=17.05,
        lon=78.05,
        crop="Maize",
        sowing=dt.date(2025, 6, 15),
        irrigation="rain-fed",
        source=None,
        area_ha=2.0,
        soil_override=None,
        rain_change=0.0,
        temp_change=0.0,
    )
    base.update(over)
    return season.FieldRequest(**base)


def run(req, **over):
    kwargs = dict(
        geo=GEO,
        soil_grid=soil_grid(),
        climatology=climatology(),
        predictions=None,
        today=dt.date(2025, 7, 15),
        fetch=observed_fetch(),
    )
    kwargs.update(over)
    return season.run_field(req, **kwargs)


def test_point_in_polygon_with_hole_and_multipolygon():
    assert geo.district_at(GEO, 17.05, 78.05)["district_id"] == "TG-x"
    assert geo.district_at(GEO, 17.15, 78.15) is None  # inside the hole
    assert geo.district_at(GEO, 17.05, 79.15)["district_id"] == "TG-m"
    assert geo.district_at(GEO, 20.0, 70.0) is None


def test_ac_37_point_outside_the_region_is_rejected():
    result = run(request(lat=28.6, lon=77.2))
    assert not result.ok and "outside" in result.message


def test_ac_37_district_without_prediction_still_gets_a_field_result():
    result = run(request())
    assert result.ok and result.district_pss == "Insufficient data"


def test_ac_35_observed_until_yesterday_then_scaled_climatology():
    calls = []
    result = run(request(rain_change=-0.5), fetch=observed_fetch(rain=5.0, calls=calls))
    assert result.split_date == dt.date(2025, 7, 15)  # first day not yet observed
    assert calls == [(dt.date(2025, 6, 15), dt.date(2025, 7, 14))]
    d = result.daily
    observed = d[d.index < pd.Timestamp("2025-07-15")]
    future = d[d.index >= pd.Timestamp("2025-07-15")]
    assert (observed["source"] == "observed").all() and (observed["rain"] == 5.0).all()
    assert (future["source"] == "climatology").all()
    assert np.allclose(future["rain"], 1.0)  # climatology 2 mm/day, scenario -50%
    assert len(d) == 125  # maize: 20 + 35 + 40 + 30 days


def test_temperature_scenario_applies_to_the_future_days_only():
    base = run(request()).daily
    warm = run(request(temp_change=2.0)).daily
    assert (
        warm.loc[warm.source == "observed", "tmax"] == base.loc[base.source == "observed", "tmax"]
    ).all()
    assert np.allclose(warm.loc[warm.source == "climatology", "tmax"], 35.0)
    assert warm["et0"].sum() > base["et0"].sum()


def test_ac_38_weather_service_down_falls_back_to_climatology_with_notice():
    def down(*a, **k):
        raise weather.WeatherUnavailable("down")

    result = run(request(), fetch=down)
    assert result.ok
    assert (result.daily["source"] == "climatology").all()
    assert any("weather service" in n for n in result.notices)


def test_season_entirely_in_the_past_or_future():
    past = run(request(sowing=dt.date(2024, 6, 15)))
    assert (past.daily["source"] == "observed").all()
    future = run(request(sowing=dt.date(2026, 6, 15)))
    assert (future.daily["source"] == "climatology").all()


def test_ac_40_paddy_notice_only_for_rice():
    assert any("paddy" in n.lower() for n in run(request(crop="Rice")).notices)
    assert not any("paddy" in n.lower() for n in run(request(crop="Maize")).notices)


def test_irrigated_groundwater_field_takes_the_district_class():
    preds = pd.DataFrame(
        {
            "district_id": ["TG-x"],
            "scenario": ["baseline"],
            "pss_class": ["High"],
            "level_q50": [12.0],
        }
    )
    dry = observed_fetch(rain=0.0)
    result = run(
        request(irrigation="drip", source="groundwater"),
        predictions=preds,
        fetch=dry,
        climatology=climatology(rain=0.0),
    )
    assert result.deficit_ratio >= 0.25
    assert result.stress_class == "High"
    assert result.gross_irrigation_mm == pytest.approx(result.net_irrigation_mm / 0.90)
    assert result.volume_m3 == pytest.approx(result.gross_irrigation_mm * 2.0 * 10)


def test_breakdown_adds_up_to_crop_water_need():
    r = run(request())
    total = r.rain_used_mm + r.soil_used_mm + r.unmet_mm
    assert total == pytest.approx(r.etc_mm, abs=0.5)
