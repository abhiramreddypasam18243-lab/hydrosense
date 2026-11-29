"""Baseline and scenario for a field: two runs of the same FAO-56 balance (spec section 8).

The baseline is normal weather with the baseline crop, irrigation method and default sowing date;
the scenario changes rainfall and temperature on the days still to come, and may swap the crop,
the method or shift the sowing date. Physics needs no clamping, so the field uses the levers as
set.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from hydrosense.domain import crops as c
from hydrosense.domain.scenario import ScenarioState, season_year
from hydrosense.field import catalogue, season, suggest, weather


@dataclass
class FieldPair:
    baseline: season.FieldResult
    scenario: season.FieldResult
    baseline_request: season.FieldRequest
    scenario_request: season.FieldRequest


def crops_by_season(suitability: dict[str, c.Suitability]) -> dict[str, list[str]]:
    names = [crop.name for crop in catalogue.load_crops()]
    return {
        s: [n for n in names if n in suitability and s in suitability[n].seasons]
        for s in ("kharif", "rabi")
    }


def requests(
    state: ScenarioState,
    lat: float,
    lon: float,
    today: dt.date,
    suitability: dict[str, c.Suitability],
) -> tuple[season.FieldRequest, season.FieldRequest]:
    year = season_year(state.season, today)

    def make(crop, irrigation, shift, rain, temp):
        sowing = suggest.crop_sowing_date(suitability[crop], state.season, year)
        return season.FieldRequest(
            lat=lat,
            lon=lon,
            crop=crop,
            sowing=sowing + dt.timedelta(days=shift),
            irrigation=irrigation,
            source="groundwater" if irrigation != "rain-fed" else None,
            area_ha=state.area_ha,
            rain_change=rain,
            temp_change=temp,
        )

    base = make(state.crop, state.irrigation, 0, 0.0, 0.0)
    scen = make(
        state.crop_used,
        state.irrigation_used,
        state.shift_days,
        state.rain_pct / 100,
        state.temp_c,
    )
    return base, scen


def run_pair(
    state: ScenarioState,
    lat: float,
    lon: float,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    baseline_pss: str | None,
    scenario_pss: str | None,
    today: dt.date,
    suitability: dict[str, c.Suitability] | None = None,
    fetch: Callable | None = None,
) -> FieldPair:
    """Both runs share one weather download. The field's groundwater class follows the district
    outlook of its own side (baseline or scenario)."""
    suitability = catalogue.load_suitability() if suitability is None else suitability
    base_req, scen_req = requests(state, lat, lon, today, suitability)
    shared = suggest.shared_fetch(
        fetch or weather.fetch_daily, today, min(base_req.sowing, scen_req.sowing)
    )
    common = dict(geo=geo, soil_grid=soil_grid, climatology=climatology, today=today)
    base = season.run_field(
        base_req, predictions=None, pss_override=baseline_pss, fetch=shared, **common
    )
    scen = season.run_field(
        scen_req, predictions=None, pss_override=scenario_pss, fetch=shared, **common
    )
    return FieldPair(base, scen, base_req, scen_req)


def irrigation_mm(result: season.FieldResult, request: season.FieldRequest) -> float:
    """Water to apply (gross) for an irrigated field; the unmet need for a rain-fed one."""
    return result.gross_irrigation_mm if request.irrigation != "rain-fed" else result.unmet_mm
