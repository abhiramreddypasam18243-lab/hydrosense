"""Field planner sections: lower-water crops, the one-year plan and water-saving tips
(spec 7.5, 7.6; AC-41 to AC-46)."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from hydrosense.app import common
from hydrosense.domain import crops as c
from hydrosense.domain import rules as rules_mod
from hydrosense.field import catalogue, suggest

SEASON_LABELS = {"kharif": "Kharif (monsoon)", "rabi": "Rabi (winter)"}


def season_of(sowing: dt.date) -> tuple[str, int]:
    """Kharif for sowing in May-October, else rabi; rabi sown in Jan-Apr belongs to the
    previous year's season."""
    if 5 <= sowing.month <= 10:
        return "kharif", sowing.year
    return "rabi", sowing.year if sowing.month >= 11 else sowing.year - 1


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _suggest(lat, lon, season_name, year, irrigation, source, area, override, today_iso):
    return suggest.suggest(
        lat,
        lon,
        season_name,
        year,
        irrigation,
        source,
        area,
        geo=common.load_districts(),
        soil_grid=common.load_table("soil_grid.parquet"),
        climatology=common.load_table("power_climatology.parquet"),
        predictions=common.load_table("predictions.parquet"),
        today=dt.date.fromisoformat(today_iso),
        soil_override=override,
    )


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _method_saving(lat, lon, crop, sowing_iso, from_m, to_m, area, today_iso):
    return suggest.method_saving(
        lat,
        lon,
        crop,
        dt.date.fromisoformat(sowing_iso),
        from_m,
        to_m,
        area,
        geo=common.load_districts(),
        soil_grid=common.load_table("soil_grid.parquet"),
        climatology=common.load_table("power_climatology.parquet"),
        today=dt.date.fromisoformat(today_iso),
    )


def _table(s: suggest.Suggestions, area: float | None) -> pd.DataFrame:
    rows = []
    for rank, o in enumerate(s.options, start=1):
        row = {
            "#": rank,
            "Crop": o.crop + (" · high water use" if o.crop in s.badges else ""),
            "Irrigation need (mm)": round(o.gross_mm),
            "Rain covers": f"{1 - o.deficit_ratio:.0%}",
            "Why": o.reason,
        }
        if area:
            row["Water (m³)"] = round(o.volume_m3 or 0)
        rows.append(row)
    return pd.DataFrame(rows)


def render_suggestions(req, r, today: dt.date) -> None:
    current, year = season_of(req.sowing)
    args = (req.lat, req.lon)
    with st.spinner("Comparing crops for this field..."):
        sug = {
            s: _suggest(
                *args,
                s,
                year,
                req.irrigation,
                req.source,
                req.area_ha,
                req.soil_override,
                today.isoformat(),
            )
            for s in ("kharif", "rabi")
        }

    st.divider()
    st.subheader("Lower-water crops for this field")
    any_s = sug[current]
    st.caption(
        f"Soil here: {(any_s.soil_texture or 'unknown').lower()} ({any_s.soil_group or '?'} "
        "soil). Crops are checked against FAO EcoCrop temperature and soil ranges and the "
        "MIRCA2000 Andhra Pradesh crop calendar, then ranked by the irrigation they would need "
        + ("with your method." if req.irrigation != "rain-fed" else "beyond rain.")
    )
    order = [current] + [s for s in ("kharif", "rabi") if s != current]
    for tab, s in zip(st.tabs([SEASON_LABELS[s] for s in order]), order, strict=True):
        with tab:
            res = sug[s]
            if res.message:
                st.info(res.message)
            if res.options:
                st.dataframe(_table(res, req.area_ha), hide_index=True, width="stretch")
            if res.badges:
                st.caption(
                    "High water use: needs more than the median of these crops, and groundwater "
                    f"in this district is under stress ({res.district_pss})."
                )
            with st.expander("Not suggested, and why"):
                for crop, why in res.excluded:
                    st.markdown(f"- **{crop}**: {why}")

    # One-year plan --------------------------------------------------------------------------
    st.subheader("One-year plan")
    best = suggest.default_plan(sug["kharif"], sug["rabi"])
    if not best:
        st.info("No crop in the catalogue suits this field in either season.")
    else:
        mine = {}
        cols = st.columns(len(best))
        for col, s in zip(cols, best, strict=True):
            names = [o.crop for o in sug[s].options]
            pick = col.selectbox(SEASON_LABELS[s], names, index=0, key=f"plan_{s}")
            mine[s] = next(o for o in sug[s].options if o.crop == pick)
        area = req.area_ha or 1.0
        mm, m3 = c.plan_total(mine, area)
        d_mm, d_m3 = c.plan_difference(mine, best, area)
        p1, p2 = st.columns(2)
        p1.metric(
            "Your plan: irrigation for the year",
            f"{mm:.0f} mm",
            help=f"About {m3:,.0f} m³ for {area:g} ha.",
        )
        if abs(d_mm) < 0.5:
            p2.metric(
                "Compared with the lowest-water plan",
                "Same plan",
                help="Your picks are the lowest-water crops for each season.",
            )
        else:
            p2.metric(
                "Compared with the lowest-water plan",
                f"{d_mm:+.0f} mm",
                f"{d_m3:+,.0f} m³ for {area:g} ha",
                delta_color="inverse",
            )

    # Water-saving tips ----------------------------------------------------------------------
    st.subheader("Water-saving tips")
    soe = common.load_table("official_soe.parquet")
    share = None
    if soe is not None and "share_critical_oe" in soe.columns:
        rows = soe[soe.district_id == r.district_id].sort_values("year")
        if not rows.empty and pd.notna(rows["share_critical_oe"].iloc[-1]):
            share = float(rows["share_critical_oe"].iloc[-1])
    ctx = {
        "irrigation": req.irrigation,
        "deficit_ratio": r.deficit_ratio,
        "district_pss": r.district_pss,
        "share_critical_oe": share,
        "mean_et0": float(r.daily["et0"].mean()),
        "crop_high_water": req.crop in sug[current].badges,
    }
    tips = rules_mod.applicable(catalogue.load_rules(), ctx)
    if not tips:
        st.caption("No specific tips for this field and season.")
    for rule in tips:
        extra = ""
        if rule.id == "micro_irrigation":
            s = _method_saving(
                req.lat,
                req.lon,
                req.crop,
                req.sowing.isoformat(),
                "flood",
                "drip",
                req.area_ha,
                today.isoformat(),
            )
            vol = f" ({s.saving_m3:,.0f} m³)" if s.saving_m3 else ""
            extra = f" For this field: **{s.saving_mm:.0f} mm less**{vol} to pump this season."
        elif rule.id == "lower_water_crop" and sug[current].options:
            alt = sug[current].options[0]
            mine_opt = next((o for o in sug[current].options if o.crop == req.crop), None)
            if mine_opt and alt.crop != req.crop:
                extra = (
                    f" **{alt.crop}** would need {mine_opt.gross_mm - alt.gross_mm:.0f} mm "
                    "less irrigation here."
                )
        st.markdown(f"**{rule.tip}**{extra}  \n{rule.rationale}")
        st.caption(f"Source: {rule.source}")
