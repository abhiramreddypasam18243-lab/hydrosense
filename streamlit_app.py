"""HydroSense entry point: `streamlit run streamlit_app.py`."""

import streamlit as st

from hydrosense.app import common

st.set_page_config(page_title="HydroSense", page_icon="💧", layout="wide")
common.inject_css()

page = st.navigation(
    [
        st.Page("hydrosense/app/views/map.py", title="Map", icon=":material/map:", default=True),
        st.Page("hydrosense/app/views/district.py", title="District", icon=":material/insights:"),
        st.Page(
            "hydrosense/app/views/field.py", title="Field planner", icon=":material/agriculture:"
        ),
        st.Page("hydrosense/app/views/scenarios.py", title="Scenarios", icon=":material/tune:"),
        st.Page(
            "hydrosense/app/views/compare.py", title="Compare", icon=":material/compare_arrows:"
        ),
        st.Page(
            "hydrosense/app/views/evaluation.py", title="Evaluation", icon=":material/fact_check:"
        ),
        st.Page("hydrosense/app/views/about.py", title="About & data", icon=":material/info:"),
    ]
)
page.run()
