"""Field-model check against published crop water needs (spec 9.5, AC-77).

Each crop-region pair in ``config/published_crop_water.csv`` (cited, quoted) is run through the
same FAO-56 balance as the field planner: the district's representative point, the crop's default
sowing date and the district's 2005-2024 average weather for every day (no observed weather), so
the check is reproducible offline. The model's seasonal ETc is compared with the published value
and with FAO Training Manual 3, Table 14. This is a finding, not a target."""

from __future__ import annotations

import pandas as pd

from hydrosense.field import catalogue, season, suggest

PUBLISHED = catalogue.CONFIG / "published_crop_water.csv"
# FAO Irrigation Water Management Training Manual 3 (Brouwer & Heibloem 1986), Table 14,
# https://www.fao.org/4/s2022e/s2022e07.htm (read 2026-11-30): mm per total growing period.
FAO_TM3 = {
    "Rice": (450, 700),
    "Maize": (500, 800),
    "Groundnut": (500, 700),  # "Peanut"
    "Cotton": (700, 1300),
    "Sorghum": (450, 650),  # "Sorghum/Millet"
    "Wheat": (450, 650),  # "Barley/Oats/Wheat"
    "Sunflower": (600, 1000),
    "Soybean": (450, 700),
}
YEAR = 2025  # any year: every day uses the climatology


def load() -> pd.DataFrame:
    return pd.read_csv(PUBLISHED)


def run(
    points: pd.DataFrame,
    *,
    geo: dict,
    soil_grid: pd.DataFrame,
    climatology: pd.DataFrame,
    table: pd.DataFrame | None = None,
) -> pd.DataFrame:
    table = load() if table is None else table
    suitability = catalogue.load_suitability()
    out = []
    for r in table.itertuples():
        pt = points[points.district_id == r.district_id].iloc[0]
        sowing = suggest.crop_sowing_date(suitability[r.crop], r.season, YEAR)

        def no_weather(*_a, **_k):
            raise AssertionError("the check uses average weather only")

        res = season.run_field(
            season.FieldRequest(
                float(pt.lat), float(pt.lon), r.crop, sowing, "flood", "groundwater", 1.0
            ),
            geo=geo,
            soil_grid=soil_grid,
            climatology=climatology,
            predictions=None,
            today=sowing,  # nothing observed: average weather for the whole season
            fetch=no_weather,
        )
        lo, hi = float(r.published_min_mm), float(r.published_max_mm)
        mid = (lo + hi) / 2
        fao = FAO_TM3.get(r.crop)
        out.append(
            {
                "crop": r.crop,
                "season": r.season,
                "location": r.location,
                "sowing": sowing.isoformat(),
                "model_etc_mm": round(res.etc_mm, 1),
                "published_mm": f"{lo:g}" if lo == hi else f"{lo:g}–{hi:g}",
                "difference_pct": round(100 * (res.etc_mm - mid) / mid, 1),
                "inside_published_range": bool(lo <= res.etc_mm <= hi) if lo != hi else None,
                "fao_tm3_mm": f"{fao[0]}–{fao[1]}" if fao else None,
                "inside_fao_tm3": bool(fao[0] <= res.etc_mm <= fao[1]) if fao else None,
                "quantity": r.quantity,
                "citation": r.citation,
                "caveat": r.caveat,
            }
        )
    return pd.DataFrame(out)
