"""Map page: predicted seasonal stress and other district layers (spec section 12)."""

import json

import pandas as pd
import plotly.express as px
import streamlit as st

from hydrosense.app import common

common.header(
    "Andhra Pradesh · Telangana",
    "Groundwater stress map",
    "Next-season groundwater stress for each district, with official CGWB figures, long-term "
    "trends and last season's rainfall as extra layers.",
)

geo = common.load_districts()
if geo is None:
    st.info("No district data has been exported yet. Run `hydro boundaries` and `hydro export`.")
    common.footer()
    st.stop()

props = pd.DataFrame([f["properties"] for f in geo["features"]])[["district_id", "name", "state"]]
pred = common.load_table("predictions.parquet")
soe = common.load_table("official_soe.parquet")
trends = common.load_table("trends.parquet")
rain = common.load_table("history_rain.parquet")

LAYERS = {
    "Predicted stress (next season)": pred is not None,
    "Official: critical + over-exploited mandals": soe is not None
    and "share_critical_oe" in soe.columns,
    "Groundwater trend (May)": trends is not None,
    "Last monsoon rainfall": rain is not None,
}
available = [k for k, ok in LAYERS.items() if ok] or ["Districts"]
layer = st.radio("Layer", available, horizontal=True, label_visibility="collapsed")

df = props.copy()
hover: dict = {"district_id": False, "state": True}
color_map: dict = {}
order: list = []
note = ""

if layer.startswith("Predicted"):
    base = pred[pred.scenario == "baseline"]
    season = base["season"].iloc[0]
    wy = int(base["water_year"].iloc[0])
    when = common.season_label(wy, season)
    df = df.merge(base, on="district_id", how="left")
    df["value"] = df["pss_class"].fillna("Insufficient data")
    df["Predicted depth"] = [
        "—" if pd.isna(m) else f"{m:.1f} m (80%: {lo:.1f}–{hi:.1f} m)"
        for m, lo, hi in zip(df.level_q50, df.level_q10, df.level_q90, strict=True)
    ]
    df["Top factors"] = [
        "<br>".join(f["text"] for f in json.loads(t)) if isinstance(t, str) and t != "[]" else "—"
        for t in df["top_factors"]
    ]
    hover.update({"Predicted depth": True, "Top factors": True})
    color_map, order = common.PSS_COLORS, list(common.PSS_COLORS)
    note = (
        f"{when}, assuming normal rainfall. The class compares the predicted seasonal change with "
        "the district's own 1991–2020 changes (Normal < 70th percentile ≤ Moderate < 85th ≤ High "
        "< 95th ≤ Severe)."
    )
elif layer.startswith("Official"):
    latest = int(soe["year"].max())
    s = soe[soe.year == latest]
    df = df.merge(s, on="district_id", how="left")
    df["value"] = (
        pd.cut(
            df["share_critical_oe"] * 100,
            bins=[-0.1, 0.0, 10, 25, 50, 100],
            labels=["None", "Up to 10%", "10–25%", "25–50%", "Over 50%"],
        )
        .astype(str)
        .replace("nan", "Insufficient data")
    )
    df["Mandals"] = [
        "—" if pd.isna(t) else f"{int(c)} critical, {int(o)} over-exploited of {int(t)}"
        for c, o, t in zip(df.critical, df.over_exploited, df.total_units, strict=True)
    ]
    df["District stage of extraction"] = [
        "—" if pd.isna(v) else f"{v:.1f}% ({c}, derived)"
        for v, c in zip(df.soe_pct, df.derived_category, strict=True)
    ]
    hover.update({"Mandals": True, "District stage of extraction": True})
    color_map, order = common.SHARE_COLORS, list(common.SHARE_COLORS)
    note = (
        f"CGWB assessment {latest}: share of each district's mandals that are Critical or "
        "Over-exploited."
    )
elif layer.startswith("Groundwater trend"):
    t = trends[trends.season == "pre"]
    df = df.merge(t, on="district_id", how="left")
    df["value"] = df["label"].fillna("Insufficient history")
    df["Trend"] = [
        "—" if pd.isna(s) else f"{s:+.2f} m/year (p = {p:.3f}, {int(n)} wells)"
        for s, p, n in zip(df.sen_slope_m_per_yr, df.mk_p, df.n_wells, strict=True)
    ]
    hover.update({"Trend": True})
    color_map, order = common.TREND_COLORS, list(common.TREND_COLORS)
    note = (
        "Pre-monsoon (May) depth trend, Regional Kendall test over wells with 10+ years of "
        "readings."
    )
elif layer.startswith("Last monsoon"):
    r = rain[rain.window == "monsoon"]
    last = int(r["water_year"].max())
    r = r[r.water_year == last].rename(columns={"value": "rain_mm"})
    df = df.merge(r, on="district_id", how="left")
    df["value"] = df["imd_category"].fillna("Insufficient data")
    df["Rainfall"] = [
        "—" if pd.isna(v) else f"{v:.0f} mm ({a:+.0f}% vs normal {n:.0f} mm)"
        for v, a, n in zip(df.rain_mm, df.anomaly_pct, df.normal, strict=True)
    ]
    hover.update({"Rainfall": True})
    color_map = {**common.IMD_COLORS, "Insufficient data": common.PALETTE["insufficient"]}
    order = list(color_map)
    note = f"June–October {last} rainfall, IMD categories from the anomaly against 1991–2020."
else:
    df["value"] = df["state"]
    color_map = common.PALETTE

fig = px.choropleth(
    df,
    geojson=geo,
    locations="district_id",
    featureidkey="properties.district_id",
    color="value",
    color_discrete_map=color_map,
    category_orders={"value": [o for o in order if o in set(df["value"])]} if order else None,
    hover_name="name",
    hover_data=hover,
    labels={"value": "", "state": "State"},
)
fig.update_geos(fitbounds="locations", visible=False)
fig.update_traces(marker_line_color="white", marker_line_width=0.8)
fig.update_layout(
    height=600,
    margin=dict(l=0, r=0, t=0, b=0),
    legend=dict(orientation="h", yanchor="bottom", y=0.0, x=0.0, title=None),
    paper_bgcolor="rgba(0,0,0,0)",
    geo_bgcolor="rgba(0,0,0,0)",
)
st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
if note:
    st.caption(note)
if layer.startswith("Predicted"):
    counts = df["value"].value_counts()
    cols = st.columns(len(common.PSS_COLORS))
    for col, label in zip(cols, common.PSS_COLORS, strict=True):
        col.metric(label, int(counts.get(label, 0)))

common.footer()
