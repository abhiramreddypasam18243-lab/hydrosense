"""Scenario levers, clamping and the shareable link (spec section 8, D-08).

Pure functions: the lever ranges, snapping a value onto its lever, clamping to a training range,
and turning the scenario state into URL query parameters and back. A link someone edits by hand
is snapped and clipped onto the levers, never trusted as is.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass

# (min, max, step) for each numeric lever (spec section 8, *initial*).
RAIN_PCT = (-40, 40, 5)
TEMP_C = (0.0, 2.0, 0.5)
SOWING_SHIFT_DAYS = (-30, 30, 1)
AREA_HA = (0.1, 1000.0, 0.1)
IRRIGATION = ("rain-fed", "flood", "sprinkler", "drip")
SEASONS = ("kharif", "rabi")


def snap(value: float, lo: float, hi: float, step: float) -> float:
    """Clip to [lo, hi] and round to the nearest step counted from lo."""
    value = min(max(float(value), lo), hi)
    return round(lo + round((value - lo) / step) * step, 6)


def clamp(value: float, lo: float, hi: float) -> tuple[float, bool]:
    """The value limited to [lo, hi], and whether it had to be limited."""
    used = min(max(value, lo), hi)
    return used, used != value


def season_year(season: str, today: dt.date) -> int:
    """Start year of the current or next season: kharif runs June to October, rabi November to
    March (spec section 3), so a season that has ended moves to next year."""
    if season == "kharif":
        return today.year if today.month <= 10 else today.year + 1
    return today.year if today.month >= 4 else today.year - 1


@dataclass(frozen=True)
class ScenarioState:
    district: str
    season: str
    crop: str
    irrigation: str = "flood"
    area_ha: float = 1.0
    rain_pct: int = 0
    temp_c: float = 0.0
    scenario_crop: str | None = None  # None: same crop as the baseline
    scenario_irrigation: str | None = None  # None: same method as the baseline
    shift_days: int = 0

    @property
    def crop_used(self) -> str:
        return self.scenario_crop or self.crop

    @property
    def irrigation_used(self) -> str:
        return self.scenario_irrigation or self.irrigation


KEYS = {
    "district": "district",
    "season": "season",
    "crop": "crop",
    "irrigation": "irr",
    "area_ha": "area",
    "rain_pct": "rain",
    "temp_c": "temp",
    "scenario_crop": "scrop",
    "scenario_irrigation": "sirr",
    "shift_days": "shift",
}


def _text(v) -> str:
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def to_query(state: ScenarioState) -> dict[str, str]:
    """Query parameters for a link; levers left at their defaults are omitted."""
    default = ScenarioState(state.district, state.season, state.crop)
    out = {}
    for name, value in asdict(state).items():
        kept = name in ("district", "season", "crop") or value != getattr(default, name)
        if kept and value is not None:
            out[KEYS[name]] = _text(value)
    return out


def _number(params: dict, key: str, default: float) -> float:
    try:
        return float(params[key])
    except (KeyError, TypeError, ValueError):
        return default


def from_query(
    params: dict,
    *,
    districts: list[str],
    crops_by_season: dict[str, list[str]],
    default_district: str,
    default_season: str,
    default_crop: str = "Maize",
) -> ScenarioState:
    """Rebuild the state from query parameters, falling back to defaults for anything unknown."""
    district = params.get("district")
    district = district if district in districts else default_district
    season = params.get("season")
    season = season if season in SEASONS else default_season
    allowed = crops_by_season.get(season, [])
    fallback = default_crop if default_crop in allowed else (allowed[0] if allowed else "")
    crop = params.get("crop") if params.get("crop") in allowed else fallback
    scrop = params.get("scrop") if params.get("scrop") in allowed else None
    irr = params.get("irr") if params.get("irr") in IRRIGATION else "flood"
    sirr = params.get("sirr") if params.get("sirr") in IRRIGATION else None
    return ScenarioState(
        district=district,
        season=season,
        crop=crop,
        irrigation=irr,
        area_ha=snap(_number(params, "area", 1.0), *AREA_HA),
        rain_pct=int(snap(_number(params, "rain", 0), *RAIN_PCT)),
        temp_c=snap(_number(params, "temp", 0.0), *TEMP_C),
        scenario_crop=None if scrop == crop else scrop,
        scenario_irrigation=None if sirr == irr else sirr,
        shift_days=int(snap(_number(params, "shift", 0), *SOWING_SHIFT_DAYS)),
    )
