"""One field, one season: weather, soil, ET0, crop curve and the water balance (spec 7.2, 5).

Days before today use observed NASA POWER weather; later days (and any missing ones) use the
district's 2005-2024 daily climatology, with rainfall and temperature changed by the scenario
(D-23). If the weather service is down, every day uses the climatology and the result says so.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from hydrosense.domain import fao56
from hydrosense.domain import waterbalance as wb
from hydrosense.field import catalogue, weather
from hydrosense.field import geo as geo_mod
from hydrosense.field import soil as soil_mod

WEATHER_COLS = ["tmax", "tmin", "rh_mean", "u2", "rs", "rain"]
PADDY_NOTICE = (
    "Paddy also needs water for land preparation (puddling), standing water and percolation, "
    "which the FAO-56 crop water need does not include, so the need shown is an underestimate."
)


@dataclass(frozen=True)
class FieldRequest:
    lat: float
    lon: float
    crop: str
    sowing: dt.date
    irrigation: str  # rain-fed, flood, sprinkler, drip
    source: str | None = None  # groundwater, surface water (irrigated fields)
    area_ha: float | None = None
    soil_override: str | None = None
    rain_change: float = 0.0  # -0.4 .. +0.4
    temp_change: float = 0.0  # 0 .. +2 °C


@dataclass
class FieldResult:
    ok: bool
    message: str = ""
    district_id: str | None = None
    district_name: str | None = None
    district_pss: str | None = None
    crop: str | None = None
    soil: soil_mod.Soil | None = None
    taw_mm: float = float("nan")
    split_date: dt.date | None = None
    deficit_ratio: float = float("nan")
    etc_mm: float = float("nan")
    rain_mm: float = float("nan")
    rain_used_mm: float = float("nan")
    soil_used_mm: float = float("nan")
    unmet_mm: float = float("nan")
    net_irrigation_mm: float = 0.0
    gross_irrigation_mm: float = 0.0
    volume_m3: float | None = None
    stress_class: str | None = None
    et0_methods: dict = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)
    daily: pd.DataFrame | None = None


def _climatology_days(clim: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    table = clim.set_index(["month", "day"])[WEATHER_COLS]
    keys = list(zip(days.month, days.day, strict=True))
    return pd.DataFrame(table.loc[keys].to_numpy(), index=days, columns=WEATHER_COLS)


def season_weather(
    req: FieldRequest,
    days: pd.DatetimeIndex,
    clim: pd.DataFrame,
    today: dt.date,
    fetch: Callable,
) -> tuple[pd.DataFrame, float, list[str]]:
    notices = []
    elevation = float(clim["elevation_m"].iloc[0]) if "elevation_m" in clim else 0.0
    out = _climatology_days(clim, days)
    out["source"] = "climatology"
    last_observed = min(days[-1].date(), today - dt.timedelta(days=1))
    if days[0].date() <= last_observed:
        try:
            obs, elev = fetch(req.lat, req.lon, days[0].date(), last_observed)
            if not np.isnan(elev):
                elevation = elev
            obs = obs.reindex(days[days.date <= last_observed])
            good = obs[["tmax", "tmin"]].notna().all(axis=1)
            for col in WEATHER_COLS:
                out.loc[good[good].index, col] = obs.loc[good, col]
            out.loc[good[good].index, "source"] = "observed"
        except weather.WeatherUnavailable:
            notices.append(
                "The weather service did not answer, so this uses the district's 2005–2024 "
                "average weather for every day."
            )
    future = out["source"] == "climatology"
    out.loc[future, "rain"] = out.loc[future, "rain"] * (1 + req.rain_change)
    out.loc[future, ["tmax", "tmin"]] = out.loc[future, ["tmax", "tmin"]] + req.temp_change
    return out, elevation, notices


def run_field(
    req: FieldRequest,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    predictions: pd.DataFrame | None,
    today: dt.date,
    fetch: Callable | None = None,
    pss_override: str | None = None,
) -> FieldResult:
    district = geo_mod.district_at(geo, req.lat, req.lon)
    if district is None:
        return FieldResult(
            False, "This point is outside the pilot region (Andhra Pradesh and Telangana)."
        )
    did = district["district_id"]
    crops = {c.name: c for c in catalogue.load_crops()}
    crop = crops[req.crop]
    clim = climatology[climatology["district_id"] == did]
    if clim.empty:
        return FieldResult(False, "No weather climatology is available for this district.")

    days = pd.date_range(req.sowing, periods=crop.length, freq="D")
    wx, elevation, notices = season_weather(req, days, clim, today, fetch or weather.fetch_daily)
    methods: dict[str, int] = {}
    et0 = []
    for d, row in wx.iterrows():
        value, method = fao56.et0_daily(row.to_dict(), req.lat, d.day_of_year, elevation)
        et0.append(value)
        methods[method] = methods.get(method, 0) + 1
    wx["et0"] = et0
    wx["kc"] = [wb.kc_on_day(crop, i) for i in range(len(days))]

    soil = soil_mod.lookup(soil_grid, req.lat, req.lon, crop.zr_m, req.soil_override)
    taw = wb.taw(soil.theta_fc, soil.theta_wp, crop.zr_m)
    rainfed = wb.run_balance(
        wx["et0"].to_numpy(), wx["rain"].to_numpy(), wx["kc"].to_numpy(), taw, crop.p
    )
    r = rainfed.deficit_ratio
    pss = "Insufficient data"
    if predictions is not None:
        row = predictions[(predictions.district_id == did) & (predictions.scenario == "baseline")]
        if not row.empty and pd.notna(row["pss_class"].iloc[0]):
            pss = str(row["pss_class"].iloc[0])
    if pss_override is not None:  # a scenario's own district outlook (spec section 8)
        pss = pss_override

    result = FieldResult(
        True,
        district_id=did,
        district_name=district.get("name"),
        district_pss=pss,
        crop=crop.name,
        soil=soil,
        taw_mm=taw,
        split_date=None,
        deficit_ratio=r,
        etc_mm=float(rainfed.etc.sum()),
        rain_mm=float(wx["rain"].sum()),
        rain_used_mm=float(rainfed.rain.sum() - rainfed.deep_percolation.sum()),
        soil_used_mm=float(rainfed.dr[-1] - rainfed.dr_start),
        unmet_mm=float(rainfed.etc.sum() - rainfed.eta.sum()),
        et0_methods=methods,
        notices=notices,
        daily=wx.assign(eta_rainfed=rainfed.eta, dr_rainfed=rainfed.dr),
    )
    future = wx.index[wx["source"] == "climatology"]
    result.split_date = future[0].date() if len(future) else None
    if req.irrigation != "rain-fed":
        irrigated = wb.run_balance(
            wx["et0"].to_numpy(),
            wx["rain"].to_numpy(),
            wx["kc"].to_numpy(),
            taw,
            crop.p,
            irrigate=True,
        )
        result.net_irrigation_mm = float(irrigated.irrigation.sum())
        result.gross_irrigation_mm = wb.gross_need(
            result.net_irrigation_mm, wb.EFFICIENCY[req.irrigation]
        )
        if req.area_ha:
            result.volume_m3 = wb.volume_m3(result.gross_irrigation_mm, req.area_ha)
    result.stress_class = wb.field_stress_class(r, req.irrigation, req.source, pss)
    if crop.name == "Rice":
        result.notices.append(PADDY_NOTICE)
    if methods.get("Hargreaves"):
        result.notices.append(
            f"{methods['Hargreaves']} days lacked humidity, wind or sunshine data and used the "
            "Hargreaves temperature formula instead of Penman–Monteith."
        )
    if "nearest" in soil.source or "Table 19" in soil.source:
        result.notices.append(f"Soil: {soil.source}.")
    return result
