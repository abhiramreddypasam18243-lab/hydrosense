"""Map page: the pilot districts (predicted stress layers arrive in step 5)."""

import pandas as pd
import plotly.express as px
import streamlit as st

from hydrosense.app import common

common.header(
    "Andhra Pradesh · Telangana",
    "Groundwater stress map",
    "Next-season groundwater stress for each district. Prediction layers appear here once the "
    "model is trained; for now the map shows the pilot districts.",
)

geo = common.load_districts()
if geo is None:
    st.info("No district data has been exported yet. Run `hydro boundaries` to build it.")
else:
    props = pd.DataFrame([f["properties"] for f in geo["features"]])
    counts = props["state"].value_counts()
    cols = st.columns(3)
    cols[0].metric("Districts", len(props))
    cols[1].metric("Andhra Pradesh", int(counts.get("Andhra Pradesh", 0)))
    cols[2].metric("Telangana", int(counts.get("Telangana", 0)))

    fig = px.choropleth(
        props,
        geojson=geo,
        locations="district_id",
        featureidkey="properties.district_id",
        color="state",
        color_discrete_map=common.PALETTE,
        hover_name="name",
        hover_data={"state": True, "area_km2": ":,.0f", "district_id": False},
        labels={"state": "State", "area_km2": "Area (km²)"},
    )
    fig.update_geos(fitbounds="locations", visible=False)
    fig.update_traces(marker_line_color="white", marker_line_width=0.8)
    fig.update_layout(
        height=620,
        margin=dict(l=0, r=0, t=0, b=0),
        legend=dict(orientation="h", yanchor="bottom", y=0.01, x=0.01, title=None),
        paper_bgcolor="rgba(0,0,0,0)",
        geo_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})

common.footer()
