"""District page: groundwater history, trends, rainfall and official stage of extraction (AC-25)."""

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from hydrosense.app import common
from hydrosense.domain import insights

common.header(
    "District",
    "District history",
    "Groundwater levels measured by CGWB wells, long-term trends, seasonal rainfall and the "
    "official stage of groundwater extraction.",
)

geo = common.load_districts()
levels = common.load_table("history_levels.parquet")
if geo is None or levels is None:
    st.info("No district history has been exported yet. Run `hydro export`.")
    common.footer()
    st.stop()

props = pd.DataFrame([f["properties"] for f in geo["features"]]).sort_values(["state", "name"])
labels = {r.district_id: f"{r.name} ({r.state})" for r in props.itertuples()}
ids = list(labels)
wanted = st.query_params.get("district")
default = ids.index(wanted) if wanted in ids else 0
district = st.selectbox("District", ids, index=default, format_func=labels.get)
st.query_params["district"] = district
name = labels[district]

# Trend badges -------------------------------------------------------------------------------
trends = common.load_table("trends.parquet")
cols = st.columns(2)
for col, season, title in (
    (cols[0], "pre", "Pre-monsoon (May)"),
    (cols[1], "post", "Post-monsoon (Nov)"),
):
    row = (
        None
        if trends is None
        else trends[(trends.district_id == district) & (trends.season == season)]
    )
    if row is None or row.empty:
        col.metric(title, "Insufficient data")
        continue
    r = row.iloc[0]
    if r.label == "Insufficient history":
        col.metric(
            title,
            "Insufficient history",
            help=f"{int(r.n_wells)} wells with 10+ years of readings; at least 3 are needed",
        )
        continue
    # Signed delta: deeper (+) shows a red up-arrow, shallower (-) a green down-arrow;
    # a non-significant slope is shown in neutral grey.
    direction = "deeper" if r.sen_slope_m_per_yr > 0 else "shallower"
    col.metric(
        title,
        r.label,
        f"{r.sen_slope_m_per_yr:+.2f} m/year ({direction})",
        delta_color="off" if r.label == "No significant trend" else "inverse",
        help=(
            f"Regional Kendall test over {int(r.n_wells)} wells with 10+ years of readings "
            f"({int(r.first_year)}–{int(r.last_year)}), p = {r.mk_p:.3f}. Each well is compared "
            "only with itself, so wells joining or leaving the network do not create false trends."
        ),
    )

# Next-season prediction --------------------------------------------------------------------
pred = common.load_table("predictions.parquet")
p = None if pred is None else pred[pred.district_id == district].set_index("scenario")
if p is not None and not p.empty:
    when = common.season_label(int(p["water_year"].iloc[0]), p["season"].iloc[0])
    st.subheader(f"Next reading: {when}")
    if "baseline" not in p.index or pd.isna(p.loc["baseline", "level_q50"]):
        st.info("Insufficient data: the latest reading has fewer than 3 wells, so no prediction.")
        st.markdown(insights.district_insufficient(name, when))
    else:
        b = p.loc["baseline"]
        prev = levels[
            (levels.district_id == district)
            & (levels.water_year == int(p["water_year"].iloc[0]) - 1)
            & (levels.season == p["season"].iloc[0])
        ]["median_depth_m"]
        factors = json.loads(b.top_factors)
        st.markdown(
            insights.district(
                name,
                when,
                b.level_q50,
                b.level_q10,
                b.level_q90,
                float(prev.iloc[0]) if len(prev) else None,
                factors[0]["text"] if factors else None,
            )
        )
        c1, c2, c3 = st.columns(3)
        c1.metric(
            "Predicted depth (normal rainfall)",
            f"{b.level_q50:.1f} m",
            help=f"80% range {b.level_q10:.1f}–{b.level_q90:.1f} m below ground.",
        )
        c2.metric(
            "Change from the last reading",
            f"{b.q50:+.1f} m",
            f"{b.q50:+.1f} m ({'deeper' if b.q50 > 0 else 'shallower'})",
            delta_color="inverse",
            help=f"Last reading: {b.last_depth_m:.1f} m (district median).",
        )
        c3.metric(
            "Stress class",
            b.pss_class,
            help=(
                "Where the predicted seasonal change falls in this district's own changes "
                f"for the same season, 1991–2020: {b.pss_percentile:.0f}th percentile."
                if pd.notna(b.pss_percentile)
                else "Fewer than 10 past seasons to compare with."
            ),
        )
        st.caption(f"80% range: {b.level_q10:.1f}–{b.level_q90:.1f} m below ground.")
        st.markdown(
            "**Main factors**\n" + "\n".join(f"- {f['text']}" for f in json.loads(b.top_factors))
        )
        rows = []
        for name, label in (
            ("minus20", "20% less rain"),
            ("baseline", "Normal rain"),
            ("plus20", "20% more rain"),
        ):
            if name in p.index and pd.notna(p.loc[name, "level_q50"]):
                r = p.loc[name]
                rows.append(
                    {
                        "Scenario": label,
                        "Rainfall (mm)": round(r.window_rain_mm),
                        "Predicted depth (m)": round(r.level_q50, 1),
                        "80% range (m)": f"{r.level_q10:.1f}–{r.level_q90:.1f}",
                        "Stress class": r.pss_class,
                    }
                )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

# Groundwater levels ------------------------------------------------------------------------
st.subheader("Groundwater level")
lv = levels[(levels.district_id == district) & levels.season.isin(["pre", "post"])]
if lv.empty:
    st.info("Insufficient data: no CGWB wells with readings in this district.")
else:
    fig = go.Figure()
    for season, label, color in (
        ("pre", "May (pre-monsoon)", "#B5651D"),
        ("post", "November (post-monsoon)", "#0E7490"),
    ):
        s = lv[lv.season == season].sort_values("water_year")
        year = s.water_year + (1 if season == "pre" else 0)  # May of water year y is in y + 1
        fig.add_trace(
            go.Scatter(
                x=year,
                y=s.median_depth_m,
                name=label,
                mode="lines+markers",
                line=dict(color=color, width=2),
                marker=dict(size=5),
                customdata=s.n_wells,
                hovertemplate="%{x}: %{y:.1f} m below ground<br>%{customdata} wells<extra></extra>",
            )
        )
    fig.update_yaxes(autorange="reversed", title="Depth to water (m below ground)")
    fig.update_xaxes(title=None)
    fig.update_layout(
        height=360,
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h", y=1.08),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
    st.caption(
        "Median depth over the district's wells at each reading. Lower on the chart = deeper water."
    )

# Rainfall ----------------------------------------------------------------------------------
st.subheader("Monsoon rainfall (June–October)")
rain = common.load_table("history_rain.parquet")
r = (
    None
    if rain is None
    else rain[(rain.district_id == district) & (rain.window == "monsoon")].sort_values("water_year")
)
if r is None or r.empty:
    st.info("Insufficient data: no rainfall series for this district.")
else:
    fig = go.Figure(
        go.Bar(
            x=r.water_year,
            y=r.value,
            marker_color=[common.IMD_COLORS.get(c, "#B8C4CC") for c in r.imd_category],
            customdata=list(zip(r.imd_category, r.anomaly_pct.round(0), strict=True)),
            hovertemplate=(
                "%{x}: %{y:.0f} mm<br>%{customdata[0]} (%{customdata[1]:+.0f}%)<extra></extra>"
            ),
            showlegend=False,
        )
    )
    fig.add_hline(
        y=float(r.normal.iloc[0]),
        line_dash="dot",
        line_color="#0F2A37",
        annotation_text=f"normal {r.normal.iloc[0]:.0f} mm (1991–2020)",
        annotation_position="top left",
    )
    fig.update_yaxes(title="mm")
    fig.update_layout(
        height=300,
        margin=dict(l=0, r=0, t=10, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
    legend = " &nbsp; ".join(
        f'<span style="color:{c}">&#9632;</span> {k}' for k, c in common.IMD_COLORS.items()
    )
    st.markdown(
        f'<span style="font-size:.85rem;color:#4A5D68">{legend} &nbsp;— IMD categories</span>',
        unsafe_allow_html=True,
    )

# Official stage of extraction ---------------------------------------------------------------
st.subheader("Official stage of groundwater extraction (CGWB)")
soe = common.load_table("official_soe.parquet")
s = None if soe is None else soe[soe.district_id == district].sort_values("year")
if s is None or s.empty:
    st.info("No CGWB assessment for this district in the current boundaries.")
else:
    shown = s.rename(
        columns={
            "year": "Assessment",
            "soe_pct": "Stage of extraction (%)",
            "derived_category": "Category (derived)",
        }
    )
    cols = ["Assessment", "Stage of extraction (%)", "Category (derived)"]
    if "total_units" in shown:
        shown["Mandals: critical / over-exploited / total"] = [
            "—" if pd.isna(t) else f"{int(c)} / {int(o)} / {int(t)}"
            for c, o, t in zip(shown.critical, shown.over_exploited, shown.total_units, strict=True)
        ]
        cols.append("Mandals: critical / over-exploited / total")
    st.dataframe(shown[cols], hide_index=True, width="stretch")
    st.caption(
        "CGWB categorises mandals, not districts. The category shown applies CGWB's thresholds "
        "(≤ 70% Safe, ≤ 90% Semi-critical, ≤ 100% Critical, above Over-exploited) to the district "
        "average, so stressed mandals can hide inside a Safe district."
    )

common.footer()
