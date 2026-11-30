"""Compare page: up to three districts, next season vs last year and normal, crop vs crop for a
field (spec 7.4, 12, AC-53)."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from hydrosense.app import common
from hydrosense.domain import scenario as sc
from hydrosense.field import catalogue
from hydrosense.field import compare as fc
from hydrosense.field import scenario as fs

common.header(
    "Compare",
    "Compare districts, seasons and crops",
    "Put up to three districts on the same axes, see how next season compares with last year "
    "and with normal, and compare the water two or three crops need in the same field.",
)

geo = common.load_districts()
levels = common.load_table("history_levels.parquet")
if geo is None or levels is None:
    st.info("No district history has been exported yet. Run `hydro export`.")
    common.footer()
    st.stop()

props = pd.DataFrame([f["properties"] for f in geo["features"]]).sort_values(["state", "name"])
labels = {r.district_id: f"{r.name} ({r.state})" for r in props.itertuples()}
short = {r.district_id: r.name for r in props.itertuples()}
ids = list(labels)
COLORS = ["#0E7490", "#B5651D", "#6A4C93"]

if "cmp_districts" not in st.session_state:
    wanted = [d for d in st.query_params.get("districts", "").split(",") if d in ids]
    st.session_state["cmp_districts"] = wanted[:3] or ids[:2]
chosen = st.multiselect(
    "Districts (up to 3)",
    ids,
    key="cmp_districts",
    max_selections=3,
    format_func=labels.get,
)
st.query_params["districts"] = ",".join(chosen)
season = st.radio(
    "Reading",
    ["pre", "post"],
    horizontal=True,
    format_func={"pre": "May (pre-monsoon)", "post": "November (post-monsoon)"}.get,
)

# Districts on shared axes -------------------------------------------------------------------
st.subheader("Groundwater depth on the same axes")
fig = go.Figure()
for color, d in zip(COLORS, chosen, strict=False):
    s = levels[(levels.district_id == d) & (levels.season == season)].sort_values("water_year")
    year = s.water_year + (1 if season == "pre" else 0)
    fig.add_trace(
        go.Scatter(
            x=year,
            y=s.median_depth_m,
            name=short[d],
            mode="lines+markers",
            line=dict(color=color),
            hovertemplate="%{x}: %{y:.1f} m<extra>" + short[d] + "</extra>",
        )
    )
fig.update_layout(
    height=360,
    margin=dict(l=0, r=0, t=10, b=0),
    yaxis=dict(title="Depth to water (m below ground)", autorange="reversed"),
    xaxis_title="Year",
    legend=dict(orientation="h", y=1.1),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
)
st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
st.caption("District median of the CGWB wells read in that month. Deeper is lower on the chart.")

# Next season vs last year and normal -----------------------------------------------------------
pred = common.load_table("predictions.parquet")
rows = common.load_table("scenario_rows.parquet")
base = common.load_table("scenario_base_changes.parquet")


def _signed(v: float) -> str:
    if pd.isna(v):
        return "—"
    return f"{v:+.2f} m ({'deeper' if v > 0 else 'shallower'})"


if pred is not None and rows is not None and base is not None:
    p = pred[pred.scenario == "baseline"]
    wy, tseason = int(p["water_year"].iloc[0]), p["season"].iloc[0]
    when = common.season_label(wy, tseason)
    st.subheader(f"Next reading, {when}: vs last year and normal")
    out = []
    for d in chosen:
        pr = p[p.district_id == d]
        rr = rows[rows.district_id == d]
        hist = base[(base.district_id == d) & (base.season == tseason)]["paired_change_m"]
        ok = not pr.empty and pd.notna(pr["q50"].iloc[0])
        out.append(
            {
                "District": labels[d],
                "Predicted change": (
                    f"{_signed(pr.q50.iloc[0])}, 80% range {pr.q10.iloc[0]:+.2f} to "
                    f"{pr.q90.iloc[0]:+.2f} m"
                    if ok
                    else "Insufficient data"
                ),
                "Same season last year": _signed(rr.change_last_year_m.iloc[0])
                if not rr.empty
                else "—",
                "Normal (1991–2020)": _signed(hist.mean()) if len(hist) else "Insufficient history",
                "Predicted depth": f"{pr.level_q50.iloc[0]:.1f} m" if ok else "—",
                "Depth same season last year": (
                    f"{rr.depth_same_season_last_year_m.iloc[0]:.1f} m"
                    if not rr.empty and pd.notna(rr.depth_same_season_last_year_m.iloc[0])
                    else "—"
                ),
            }
        )
    st.dataframe(pd.DataFrame(out), hide_index=True, width="stretch")
    st.caption(
        "Changes are seasonal changes in depth measured on the same wells (positive = water "
        "table falling). Predictions assume normal rainfall; the normal is the mean of the "
        "district's paired-well changes for that season, 1991–2020."
    )

rain = common.load_table("history_rain.parquet")
if rain is not None and chosen:
    window = "monsoon" if season == "post" else "rabi"
    r = rain[(rain.window == window) & rain.district_id.isin(chosen)]
    if not r.empty:
        last = int(r["water_year"].max())

        def _label(y: int) -> str:  # rabi of water year y runs November y to April y + 1
            return f"{y}" if window == "monsoon" else f"{y}–{(y + 1) % 100:02d}"

        name = {"monsoon": "June–October", "rabi": "November–April"}[window]
        st.subheader(f"Rainfall: {name} {_label(last)} vs the year before and normal")
        table = []
        for d in chosen:
            now = r[(r.district_id == d) & (r.water_year == last)]
            before = r[(r.district_id == d) & (r.water_year == last - 1)]
            table.append(
                {
                    "District": labels[d],
                    _label(last): f"{now.value.iloc[0]:.0f} mm ({now.imd_category.iloc[0]})"
                    if not now.empty
                    else "—",
                    _label(last - 1): f"{before.value.iloc[0]:.0f} mm" if not before.empty else "—",
                    "Normal (1991–2020)": f"{now.normal.iloc[0]:.0f} mm" if not now.empty else "—",
                    "vs normal": f"{now.anomaly_pct.iloc[0]:+.0f}%" if not now.empty else "—",
                }
            )
        st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")

# Crop vs crop ----------------------------------------------------------------------------------
st.subheader("Crop vs crop for a field")
grid = common.load_table("soil_grid.parquet")
clim = common.load_table("power_climatology.parquet")
if grid is None or clim is None:
    st.info("Field data has not been exported yet.")
    common.footer()
    st.stop()
suitability = catalogue.load_suitability()
by_season = fs.crops_by_season(suitability)
today = dt.date.today()
c1, c2, c3 = st.columns(3)
lat = c1.number_input(
    "Latitude (°N)",
    12.5,
    20.0,
    float(st.session_state.get("field_lat", 17.05)),
    step=0.01,
    format="%.4f",
)
lon = c2.number_input(
    "Longitude (°E)",
    76.7,
    84.8,
    float(st.session_state.get("field_lon", 78.10)),
    step=0.01,
    format="%.4f",
)
area = c3.number_input("Field area (hectares)", 0.1, 1000.0, 1.0, step=0.5)
c4, c5 = st.columns(2)
crop_season = c4.radio("Season", sc.SEASONS, horizontal=True, format_func=str.title)
irrigation = c5.selectbox("Irrigation", sc.IRRIGATION, index=1)
picked = st.multiselect("Crops (2 or 3)", by_season[crop_season], key="cmp_crops", max_selections=3)
if st.button("Compare crops", key="cmp_run", type="primary", disabled=len(picked) < 2):
    st.session_state["cmp_result"] = (
        (lat, lon, tuple(picked), crop_season, irrigation, area),
        fc.compare_crops(
            float(lat),
            float(lon),
            picked,
            crop_season,
            irrigation,
            float(area),
            geo=geo,
            soil_grid=grid,
            climatology=clim,
            predictions=pred,
            today=today,
            suitability=suitability,
        ),
    )
saved = st.session_state.get("cmp_result")
if saved and saved[0] == (lat, lon, tuple(picked), crop_season, irrigation, area):
    res = saved[1]
    year = sc.season_year(crop_season, today)
    st.caption(
        f"{crop_season.title()} {year}, {irrigation}, {area:g} ha in {res['district'].iloc[0]}; "
        "each crop sown on its usual date. Coordinates are not stored."
    )
    need = "Water to apply" if irrigation != "rain-fed" else "Short of need (rain-fed)"
    st.dataframe(
        pd.DataFrame(
            {
                "Crop": res["crop"],
                "Sowing": [f"{s:%d %b %Y}" for s in res["sowing"]],
                "Crop water need (mm)": res["etc_mm"].round(0),
                "Rain-fed deficit": [f"{v:.0%}" for v in res["deficit_ratio"]],
                f"{need} (mm)": res["need_mm"].round(0),
                f"For {area:g} ha (m³)": [
                    "—" if pd.isna(v) else f"{v:,.0f}" for v in res["volume_m3"]
                ],
                "Field stress": res["stress_class"],
            }
        ),
        hide_index=True,
        width="stretch",
    )
    bar = go.Figure(
        go.Bar(
            x=res["crop"],
            y=res["need_mm"],
            marker_color=COLORS[: len(res)],
            text=[f"{v:.0f} mm" for v in res["need_mm"]],
            textposition="auto",
        )
    )
    bar.update_layout(
        height=260,
        margin=dict(l=0, r=0, t=10, b=0),
        yaxis_title=f"{need} (mm)",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(bar, width="stretch", config={"displaylogo": False})

common.footer()
