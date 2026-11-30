"""Templated insights (spec 7.7, AC-54): fixed sentences filled from results, so the same inputs
always give the same text. Numbers are rounded the way the pages show them."""

from __future__ import annotations

import math

SAME_M = 0.05  # depth differences below this read as "about the same"


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text


def _depth_change(diff: float, against: str) -> str:
    if abs(diff) < SAME_M:
        return f"about the same as {against}"
    return f"{abs(diff):.1f} m {'deeper' if diff > 0 else 'shallower'} than {against}"


def district(
    name: str,
    when: str,
    level_q50: float,
    level_q10: float,
    level_q90: float,
    last_year_depth: float | None,
    main_factor: str | None,
) -> str:
    text = (
        f"Predicted depth in {name} for {when}: {level_q50:.1f} m below ground "
        f"(80% range {level_q10:.1f}–{level_q90:.1f} m)"
    )
    if last_year_depth is not None and not math.isnan(last_year_depth):
        text += ", " + _depth_change(level_q50 - last_year_depth, "the same season last year")
    text += "."
    if main_factor:
        text += f" Main factor: {_lower_first(main_factor)}."
    return text


def district_insufficient(name: str, when: str) -> str:
    return f"{name} has too few wells read recently for a {when} prediction (insufficient data)."


def field(
    crop: str,
    district_name: str,
    season_text: str,
    etc_mm: float,
    deficit_ratio: float,
    irrigation: str,
    gross_mm: float,
    volume_m3: float | None,
    area_ha: float | None,
) -> str:
    text = (
        f"{crop} in {district_name} ({season_text}) needs about {etc_mm:.0f} mm of water; rain "
        f"and stored soil water cover {1 - deficit_ratio:.0%} of it."
    )
    if irrigation == "rain-fed":
        return (
            text
            + f" As a rain-fed crop it would be short of about {deficit_ratio:.0%} of its need."
        )
    text += f" With {irrigation} irrigation, plan for about {gross_mm:.0f} mm"
    if volume_m3 is not None and area_ha:
        text += f" ({volume_m3:,.0f} m³ for {area_ha:g} ha)"
    return text + "."


def _rain(pct: float) -> str:
    if pct == 0:
        return "normal rain"
    return f"{abs(pct):.0f}% {'more' if pct > 0 else 'less'} rain"


def _temp(c: float) -> str:
    return "normal temperature" if c == 0 else f"{c:.1f} °C warmer"


def _water(diff_mm: float) -> str:
    if abs(diff_mm) < 0.5:
        return "the field needs the same water"
    return f"the field needs {abs(diff_mm):.0f} mm {'more' if diff_mm > 0 else 'less'} water"


def scenario(
    rain_pct: float,
    temp_c: float,
    depth_diff_m: float | None,
    class_from: str | None,
    class_to: str | None,
    need_diff_mm: float,
    district_ok: bool = True,
) -> str:
    lead = f"With {_rain(rain_pct)} and {_temp(temp_c)}, "
    if not district_ok or depth_diff_m is None:
        return lead + _water(need_diff_mm) + "."
    if abs(depth_diff_m) < 0.005:
        depth = "the predicted depth is unchanged"
    else:
        side = "deeper" if depth_diff_m > 0 else "shallower"
        depth = f"the predicted depth is {abs(depth_diff_m):.2f} m {side}"
    cls = (
        f"stress class stays {class_from}"
        if class_from == class_to
        else f"stress class {class_from} → {class_to}"
    )
    return f"{lead}{depth} ({cls}) and {_water(need_diff_mm)}."
