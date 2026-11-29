"""Field planner: FAO-56 crop water need, irrigation need and field stress (spec 7.2, 12)."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from hydrosense.app import common
from hydrosense.app.field_suggestions import render_suggestions
from hydrosense.domain import waterbalance as wb
from hydrosense.field import catalogue, season, soil

common.header(
    "Field planner",
    "Crop water need for a field",
    "Pick a place, a crop and a sowing date. HydroSense runs the FAO-56 daily soil-water balance "
    "with NASA POWER weather and SoilGrids soil, and shows how much irrigation the crop needs.",
)

geo = common.load_districts()
grid = common.load_table("soil_grid.parquet")
clim = common.load_table("power_climatology.parquet")
preds = common.load_table("predictions.parquet")
if geo is None or grid is None or clim is None:
    st.info("Field data has not been exported yet (soil grid and weather climatology).")
    common.footer()
    st.stop()

props = pd.DataFrame([f["properties"] for f in geo["features"]]).sort_values(["state", "name"])
crops = [c.name for c in catalogue.load_crops()]
today = dt.date.today()

with st.form("field"):
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Where**")
        lat = st.number_input("Latitude (°N)", 12.5, 20.0, 17.05, step=0.01, format="%.4f")
        lon = st.number_input("Longitude (°E)", 76.7, 84.8, 78.10, step=0.01, format="%.4f")
        area = st.number_input("Field area (hectares)", 0.0, 1000.0, 1.0, step=0.5)
        texture = st.selectbox("Soil", ["Automatic (SoilGrids)", *soil.textures()])
    with c2:
        st.markdown("**What**")
        crop = st.selectbox("Crop", crops, index=crops.index("Maize"))
        sowing = st.date_input("Sowing date", dt.date(today.year, 6, 15))
        irrigation = st.selectbox("Irrigation", ["rain-fed", "flood", "sprinkler", "drip"])
        source = st.selectbox("Water source (if irrigated)", ["groundwater", "surface water"])
    submitted = st.form_submit_button("Calculate", type="primary")

st.caption(
    "Coordinates are used only for this calculation and are not stored. " + common.DISCLAIMER
)

if submitted:
    # Kept only in this browser session (spec 14), so the plan pickers below can rerun the page.
    st.session_state["field_req"] = season.FieldRequest(
        lat=float(lat),
        lon=float(lon),
        crop=crop,
        sowing=sowing,
        irrigation=irrigation,
        source=source if irrigation != "rain-fed" else None,
        area_ha=float(area) or None,
        soil_override=None if texture.startswith("Automatic") else texture,
    )
req = st.session_state.get("field_req")
if req is not None:
    sowing, irrigation, area = req.sowing, req.irrigation, req.area_ha or 0.0
    with st.spinner("Fetching weather and running the water balance..."):
        r = season.run_field(
            req, geo=geo, soil_grid=grid, climatology=clim, predictions=preds, today=today
        )
    if not r.ok:
        st.error(r.message)
        st.stop()

    st.subheader(f"{r.crop} in {r.district_name}, sown {sowing:%d %b %Y}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Field stress",
        r.stress_class,
        help="From the rain-fed deficit; for irrigated fields from the district's "
        f"groundwater outlook ({r.district_pss}).",
    )
    m2.metric("Crop water need (ETc)", f"{r.etc_mm:.0f} mm")
    m3.metric(
        "Rain-fed deficit",
        f"{r.deficit_ratio:.0%}",
        help="Share of the crop's water need that rain and stored soil water do not cover.",
    )
    if irrigation == "rain-fed":
        m4.metric("Water short of need", f"{r.unmet_mm:.0f} mm")
    else:
        vol = f" · {r.volume_m3:,.0f} m³" if r.volume_m3 else ""
        m4.metric(
            "Irrigation to apply",
            f"{r.gross_irrigation_mm:.0f} mm",
            help=f"Net {r.net_irrigation_mm:.0f} mm in the root zone; "
            f"{irrigation} efficiency {wb.EFFICIENCY[irrigation]:.0%}{vol}.",
        )
        if r.volume_m3:
            st.caption(f"For {area:g} ha: about {r.volume_m3:,.0f} m³ of water.")

    parts = {
        "Rain used": r.rain_used_mm,
        "Stored soil water": max(r.soil_used_mm, 0.0),
        "Not met (rain-fed)": r.unmet_mm,
    }
    fig = go.Figure(
        go.Bar(
            x=list(parts.values()),
            y=list(parts),
            orientation="h",
            marker_color=["#0E7490", "#8CC5B8", "#E07A3F"],
            text=[f"{v:.0f} mm" for v in parts.values()],
            textposition="auto",
        )
    )
    fig.update_layout(
        height=200,
        margin=dict(l=0, r=0, t=10, b=0),
        xaxis_title="mm",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.markdown("**Where the crop's water comes from (rain-fed)**")
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})

    d = r.daily
    fig2 = go.Figure()
    fig2.add_trace(go.Bar(x=d.index, y=d["rain"], name="Rain (mm/day)", marker_color="#5AB4AC"))
    fig2.add_trace(
        go.Scatter(
            x=d.index,
            y=d["et0"] * d["kc"],
            name="Crop water need (mm/day)",
            line=dict(color="#B5651D"),
        )
    )
    if r.split_date:
        fig2.add_vline(x=pd.Timestamp(r.split_date), line_dash="dot", line_color="#0F2A37")
        fig2.add_annotation(
            x=pd.Timestamp(r.split_date),
            y=1,
            yref="paper",
            showarrow=False,
            text="average weather from here",
            xanchor="left",
        )
    fig2.update_layout(
        height=300,
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h", y=1.1),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.markdown("**The season day by day**")
    st.plotly_chart(fig2, width="stretch", config={"displaylogo": False})

    methods = ", ".join(f"{k} {v} days" for k, v in r.et0_methods.items())
    st.caption(
        f"Soil: {r.soil.source}; field capacity {r.soil.theta_fc:.2f}, wilting point "
        f"{r.soil.theta_wp:.2f} m³/m³; root-zone water {r.taw_mm:.0f} mm. Reference ET: {methods}. "
        + (
            f"Observed weather until {r.split_date - dt.timedelta(days=1):%d %b %Y}, then the "
            "district's 2005–2024 average."
            if r.split_date and len(d[d.source == "observed"])
            else ""
        )
    )
    for note in r.notices:
        st.warning(note)

    render_suggestions(req, r, today)

common.footer()
