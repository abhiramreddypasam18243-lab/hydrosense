"""Crop vs crop for one field (spec 7.4): the same FAO-56 balance for each crop, sown on its
default date for the season, with one shared weather download."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable

import pandas as pd

from hydrosense.domain import crops as c
from hydrosense.domain.scenario import season_year
from hydrosense.field import catalogue, season, suggest, weather


def compare_crops(
    lat: float,
    lon: float,
    crops: list[str],
    season_name: str,
    irrigation: str,
    area_ha: float | None,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    predictions: pd.DataFrame | None,
    today: dt.date,
    suitability: dict[str, c.Suitability] | None = None,
    fetch: Callable | None = None,
) -> pd.DataFrame:
    suitability = catalogue.load_suitability() if suitability is None else suitability
    year = season_year(season_name, today)
    sowings = {k: suggest.crop_sowing_date(suitability[k], season_name, year) for k in crops}
    shared = suggest.shared_fetch(fetch or weather.fetch_daily, today, min(sowings.values()))
    rows = []
    for crop in crops:
        req = season.FieldRequest(
            lat=lat,
            lon=lon,
            crop=crop,
            sowing=sowings[crop],
            irrigation=irrigation,
            source="groundwater" if irrigation != "rain-fed" else None,
            area_ha=area_ha,
        )
        r = season.run_field(
            req,
            geo=geo,
            soil_grid=soil_grid,
            climatology=climatology,
            predictions=predictions,
            today=today,
            fetch=shared,
        )
        if not r.ok:
            raise ValueError(r.message)
        need = r.gross_irrigation_mm if irrigation != "rain-fed" else r.unmet_mm
        rows.append(
            {
                "crop": crop,
                "sowing": sowings[crop],
                "etc_mm": r.etc_mm,
                "rain_mm": r.rain_mm,
                "deficit_ratio": r.deficit_ratio,
                "need_mm": need,
                "volume_m3": r.volume_m3 if irrigation != "rain-fed" else None,
                "stress_class": r.stress_class,
                "district": r.district_name,
            }
        )
    return pd.DataFrame(rows)
