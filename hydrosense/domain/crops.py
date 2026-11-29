"""Crop suggestions: soil texture, eligibility, ranking, badges and the one-year plan
(spec 7.5, D-09). Pure functions."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

# USDA texture classes (Soil Survey Manual) grouped into ECOCROP's light/medium/heavy soils
# (D-25): sandy -> light, loamy -> medium, clayey -> heavy.
TEXTURE_GROUPS = {
    "Sand": "light",
    "Loamy sand": "light",
    "Sandy loam": "light",
    "Loam": "medium",
    "Silt loam": "medium",
    "Silt": "medium",
    "Sandy clay loam": "medium",
    "Clay loam": "heavy",
    "Silty clay loam": "heavy",
    "Sandy clay": "heavy",
    "Silty clay": "heavy",
    "Clay": "heavy",
}
STRESSED = {"High", "Severe"}


def usda_texture(sand: float, silt: float, clay: float) -> str:
    """USDA soil texture class from percentages of sand, silt and clay (texture triangle)."""
    if silt + 1.5 * clay < 15:
        return "Sand"
    if silt + 2 * clay < 30:
        return "Loamy sand"
    if clay >= 40:
        if silt >= 40:
            return "Silty clay"
        return "Clay" if sand <= 45 else "Sandy clay"
    if clay >= 35 and sand > 45:
        return "Sandy clay"
    if clay >= 27:
        if sand <= 20:
            return "Silty clay loam"
        return "Clay loam" if sand <= 45 else "Sandy clay loam"
    if clay >= 20 and silt < 28 and sand > 45:
        return "Sandy clay loam"
    if silt >= 80 and clay < 12:
        return "Silt"
    if silt >= 50:
        return "Silt loam"
    if clay >= 7 and silt >= 28 and sand < 52:
        return "Loam"
    return "Sandy loam"


def texture_group(texture: str) -> str:
    return TEXTURE_GROUPS[texture]


@dataclass(frozen=True)
class Suitability:
    crop: str
    seasons: set[str]  # kharif, rabi, or annual (whole-year crops)
    t_min: float  # absolute temperature range (°C), compared with the season mean
    t_max: float
    soils: set[str]  # light, medium, heavy
    source: str
    sowing_month: dict = field(default_factory=dict)  # season -> month the season starts
    t_opt_min: float | None = None  # optimal range, shown in the reason
    t_opt_max: float | None = None

    def optimal(self, t: float) -> bool:
        if self.t_opt_min is None or self.t_opt_max is None:
            return False
        return self.t_opt_min <= t <= self.t_opt_max


def eligible(
    s: Suitability, season: str, soil_group: str, season_mean_t: float
) -> tuple[bool, str]:
    """Whether a crop may be suggested; the reason says which rule failed."""
    if "annual" in s.seasons:
        return False, "a whole-year crop: it occupies the field in every season"
    if season not in s.seasons:
        return False, f"not grown in the {season} season"
    if soil_group not in s.soils:
        return False, f"not suited to {soil_group} soils"
    if not s.t_min <= season_mean_t <= s.t_max:
        return False, (
            f"season temperature {season_mean_t:.1f} °C is outside {s.t_min:g}–{s.t_max:g} °C"
        )
    return True, ""


@dataclass(frozen=True)
class Option:
    crop: str
    gross_mm: float
    net_mm: float
    deficit_ratio: float
    volume_m3: float | None
    reason: str


def rank(options: list[Option]) -> list[Option]:
    """Lowest irrigation need first; ties go to the lower rain-fed deficit."""
    return sorted(options, key=lambda o: (round(o.gross_mm, 6), o.deficit_ratio, o.crop))


def high_water_crops(options: list[Option], district_pss: str | None) -> set[str]:
    """Crops above the season's median need, flagged only where groundwater is under stress."""
    if district_pss not in STRESSED or not options:
        return set()
    median = statistics.median(o.gross_mm for o in options)
    return {o.crop for o in options if o.gross_mm > median}


def plan_total(plan: dict[str, Option], area_ha: float = 1.0) -> tuple[float, float]:
    """Gross irrigation over the year (mm) and its volume (m3) for the given area."""
    mm = sum(o.gross_mm for o in plan.values())
    return mm, mm * area_ha * 10


def plan_difference(
    plan: dict[str, Option], other: dict[str, Option], area_ha: float = 1.0
) -> tuple[float, float]:
    a, b = plan_total(plan, area_ha), plan_total(other, area_ha)
    return a[0] - b[0], a[1] - b[1]
