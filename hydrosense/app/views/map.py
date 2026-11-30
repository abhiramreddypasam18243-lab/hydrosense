"""Map page: predicted seasonal stress and other district layers (spec section 12)."""

import json

import pandas as pd
import plotly.graph_objects as go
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
names = props.sort_values(["state", "name"]).set_index("district_id")
pick = st.selectbox(
    "Find a district",
    list(names.index),
    index=None,
    placeholder="Type a district name to open its page",
    format_func=lambda d: f"{names.loc[d, 'name']} ({names.loc[d, 'state']})",
)
if pick:  # AC-57: search with autocomplete opens the district page
    st.switch_page("hydrosense/app/views/district.py", query_params={"district": pick})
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
value_label = "Class"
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
        "—" if pd.isna(m) else f"{m:.1f} m below ground (80% range {lo:.1f}–{hi:.1f} m)"
        for m, lo, hi in zip(df.level_q50, df.level_q10, df.level_q90, strict=True)
    ]
    df["Season"] = when
    value_label = "Stress class"
    df["Top factors"] = [
        "<br>".join(f["text"] for f in json.loads(t)) if isinstance(t, str) and t != "[]" else "—"
        for t in df["top_factors"]
    ]
    hover.update({"Season": True, "Predicted depth": True, "Top factors": True})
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
    value_label = "Critical + over-exploited mandals"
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
    value_label = "May trend"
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
    value_label = "IMD category"
    color_map = {**common.IMD_COLORS, "Insufficient data": common.PALETTE["insufficient"]}
    order = list(color_map)
    note = f"June–October {last} rainfall, IMD categories from the anomaly against 1991–2020."
else:
    df["value"] = df["state"]
    color_map = common.PALETTE

# One choropleth trace carries the GeoJSON once (one trace per class would send a copy of the
# 0.7 MB GeoJSON per class): classes become codes 0..n-1 on a stepped colour scale, and empty
# marker traces make the labelled legend.
present = set(df["value"])
cats = [o for o in order if o in present] or sorted(present)
code = {c: i for i, c in enumerate(cats)}
n = len(cats)
scale = []
for i, c in enumerate(cats):
    scale += [[i / n, color_map[c]], [(i + 1) / n, color_map[c]]]
extra = [k for k, show in hover.items() if show and k != "state"]
custom = df[["name", "state", "value", *extra]].astype(str)
template = (
    "<b>%{customdata[0]}</b><br>State: %{customdata[1]}<br>"
    + f"{value_label}: %{{customdata[2]}}"
    + "".join(f"<br>{k}: %{{customdata[{3 + i}]}}" for i, k in enumerate(extra))
    + "<extra></extra>"
)
fig = go.Figure(
    go.Choropleth(
        geojson=common.load_display_districts(),
        locations=df["district_id"],
        featureidkey="properties.district_id",
        z=df["value"].map(code),
        zmin=-0.5,
        zmax=n - 0.5,
        colorscale=scale,
        showscale=False,
        customdata=custom.to_numpy(),
        hovertemplate=template,
        name=value_label,
        showlegend=False,
    )
)
for c in cats:
    fig.add_trace(
        go.Scattergeo(
            lon=[None],
            lat=[None],
            mode="markers",
            marker=dict(size=12, color=color_map[c], symbol="square"),
            name=c,
            showlegend=True,
        )
    )
# "Insufficient data" is grey AND hatched (AC-55): Plotly has no fill patterns, so diagonal
# lines exported by the pipeline are drawn over those districts.
hatch = common.load_json("district_hatch.json") or {}
missing = df.loc[df["value"].astype(str).str.startswith("Insufficient"), "district_id"]
lon, lat = [], []
for did in missing:
    for seg in hatch.get(did, []):
        lon += [p[0] for p in seg] + [None]
        lat += [p[1] for p in seg] + [None]
if lon:
    fig.add_trace(
        go.Scattergeo(
            lon=lon,
            lat=lat,
            mode="lines",
            line=dict(color="#7B8A94", width=1),
            hoverinfo="skip",
            name="hatched: insufficient data",
            showlegend=False,
        )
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
    st.caption(note + " Grey hatched districts have insufficient data.")
if layer.startswith("Predicted"):
    counts = df["value"].value_counts()
    cols = st.columns(len(common.PSS_COLORS))
    for col, label in zip(cols, common.PSS_COLORS, strict=True):
        col.metric(label, int(counts.get(label, 0)))

common.footer()
