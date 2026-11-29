"""Crop suggestions, the one-year plan and computed water savings for a field (spec 7.5, 7.6).

Every candidate crop is run through the same FAO-56 balance as the field planner. Ranking uses
the irrigation the crop would need beyond rain (gross, with the chosen method's efficiency; for
a rain-fed field, the net need), so a crop that suits the rain ranks first.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from hydrosense.domain import crops as c
from hydrosense.domain import waterbalance as wb
from hydrosense.field import catalogue, season, soil, weather
from hydrosense.field import geo as geo_mod

SEASON_SOWING = {"kharif": (6, 15), "rabi": (11, 15)}  # default sowing dates (D-26)
MIN_SHOWN = 3


@dataclass
class Suggestions:
    season: str
    sowing: dt.date
    district_id: str | None
    district_pss: str | None
    soil_texture: str | None
    soil_group: str | None
    options: list[c.Option] = field(default_factory=list)
    excluded: list[tuple[str, str]] = field(default_factory=list)
    badges: set[str] = field(default_factory=set)
    message: str = ""


def crop_sowing_date(suit: c.Suitability, season_name: str, year: int) -> dt.date:
    """Default sowing: the 15th of the month the crop's season starts (MIRCA2000, D-26), else
    the season's default date. Rabi months before June fall in the next calendar year."""
    month = suit.sowing_month.get(season_name)
    if month is None:
        return dt.date(year, *SEASON_SOWING[season_name])
    return dt.date(year + 1 if season_name == "rabi" and month < 6 else year, month, 15)


def shared_fetch(base: Callable, today: dt.date, start: dt.date | None = None) -> Callable:
    """Fetch the weather once, from the earliest sowing date, and hand out slices."""
    store: dict = {}

    def fetch(lat, lon, first, end, **kw):
        if "data" not in store:
            begin = min(first, start) if start else first
            last = min(begin + dt.timedelta(days=480), today - dt.timedelta(days=1))
            store["data"] = base(lat, lon, begin, last, **kw)
        df, elevation = store["data"]
        return df.loc[str(first) : str(end)], elevation

    return fetch


def season_mean_temperature(clim: pd.DataFrame, sowing: dt.date, length: int) -> float:
    days = pd.date_range(sowing, periods=length, freq="D")
    table = clim.set_index(["month", "day"])
    keys = list(zip(days.month, days.day, strict=True))
    t = table.loc[keys]
    return float(((t["tmax"] + t["tmin"]) / 2).mean())


def suggest(
    lat: float,
    lon: float,
    season_name: str,
    year: int,
    irrigation: str,
    source: str | None,
    area_ha: float | None,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    predictions: pd.DataFrame | None,
    suitability: dict[str, c.Suitability] | None = None,
    today: dt.date,
    fetch: Callable | None = None,
    soil_override: str | None = None,
) -> Suggestions:
    suitability = catalogue.load_suitability() if suitability is None else suitability
    sowing = dt.date(year, *SEASON_SOWING[season_name])
    district = geo_mod.district_at(geo, lat, lon)
    result = Suggestions(season_name, sowing, None, None, None, None)
    if district is None:
        result.message = "This point is outside the pilot region (Andhra Pradesh and Telangana)."
        return result
    result.district_id = district["district_id"]
    clim = climatology[climatology["district_id"] == result.district_id]
    texture = soil.lookup(soil_grid, lat, lon, 1.0, soil_override).texture
    result.soil_texture = texture
    result.soil_group = c.texture_group(texture) if texture else None
    method = irrigation if irrigation != "rain-fed" else "flood"
    candidates = []
    for crop in catalogue.load_crops():
        suit = suitability.get(crop.name)
        if suit is None:
            result.excluded.append((crop.name, "no suitability data"))
            continue
        if result.soil_group is None:
            result.excluded.append((crop.name, "soil texture unknown here"))
            continue
        crop_sowing = crop_sowing_date(suit, season_name, year)
        t_mean = season_mean_temperature(clim, crop_sowing, crop.length)
        ok, why = c.eligible(suit, season_name, result.soil_group, t_mean)
        if not ok:
            result.excluded.append((crop.name, why))
            continue
        candidates.append((crop, suit, crop_sowing, t_mean))
    if candidates:
        result.sowing = min(s for _, _, s, _ in candidates)
    run_fetch = shared_fetch(fetch or weather.fetch_daily, today, start=result.sowing)
    for crop, suit, crop_sowing, t_mean in candidates:
        req = season.FieldRequest(
            lat, lon, crop.name, crop_sowing, method, source, area_ha, soil_override
        )
        r = season.run_field(
            req,
            geo=geo,
            soil_grid=soil_grid,
            climatology=climatology,
            predictions=predictions,
            today=today,
            fetch=run_fetch,
        )
        gross = r.gross_irrigation_mm if irrigation != "rain-fed" else r.net_irrigation_mm
        volume = wb.volume_m3(gross, area_ha) if area_ha else None
        fit = "optimal" if suit.optimal(t_mean) else "workable"
        reason = (
            f"sown {crop_sowing:%d %b}; {texture.lower()} soil; {t_mean:.0f} °C is {fit} "
            f"for it; rain covers {1 - r.deficit_ratio:.0%} of its {r.etc_mm:.0f} mm need"
        )
        result.options.append(
            c.Option(crop.name, gross, r.net_irrigation_mm, r.deficit_ratio, volume, reason)
        )
        result.district_pss = r.district_pss
    result.options = c.rank(result.options)
    result.badges = c.high_water_crops(result.options, result.district_pss)
    if len(result.options) < MIN_SHOWN:
        result.message = (
            f"Only {len(result.options)} crop{'s' if len(result.options) != 1 else ''} in the "
            f"catalogue suit this field in {season_name}."
        )
    return result


def default_plan(*seasons: Suggestions) -> dict[str, c.Option]:
    """The top-ranked crop of each season."""
    return {s.season: s.options[0] for s in seasons if s.options}


@dataclass(frozen=True)
class Saving:
    net_mm: float
    from_mm: float
    to_mm: float
    saving_mm: float
    saving_m3: float | None


def method_saving(
    lat: float,
    lon: float,
    crop: str,
    sowing: dt.date,
    from_method: str,
    to_method: str,
    area_ha: float | None,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    today: dt.date,
    fetch: Callable | None = None,
) -> Saving:
    """Water saved by changing the irrigation method: the difference of two balance runs."""
    run_fetch = shared_fetch(fetch or weather.fetch_daily, today)
    runs = {}
    for m in (from_method, to_method):
        req = season.FieldRequest(lat, lon, crop, sowing, m, "groundwater", area_ha)
        runs[m] = season.run_field(
            req,
            geo=geo,
            soil_grid=soil_grid,
            climatology=climatology,
            predictions=None,
            today=today,
            fetch=run_fetch,
        )
    a, b = runs[from_method].gross_irrigation_mm, runs[to_method].gross_irrigation_mm
    saving = a - b
    return Saving(
        runs[from_method].net_irrigation_mm,
        a,
        b,
        saving,
        wb.volume_m3(saving, area_ha) if area_ha else None,
    )
