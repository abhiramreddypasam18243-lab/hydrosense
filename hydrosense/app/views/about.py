"""About and data page: method summary, sources, limitations, disclaimer (AC-60)."""

import pandas as pd
import streamlit as st

from hydrosense.app import common
from hydrosense.pipeline import manifest

common.header(
    "About",
    "About HydroSense and its data",
    "How the predictions are made, where the data comes from, and what the limits are.",
)

st.markdown(
    """
**What it does.** HydroSense predicts the groundwater depth that the Central Ground Water Board
will measure at its next pre-monsoon (May) or post-monsoon (November) reading for each district,
and estimates crop water stress for a field with the FAO-56 water balance.

**How.**
- *District model:* gradient-boosted trees predict the change in groundwater depth, with an
  80% range, from past levels, rainfall and temperature. Next season's rainfall is unknown,
  so it is a scenario: normal by default, or chosen by you.
- *Field model:* the FAO-56 daily soil-water balance (Penman–Monteith reference ET, crop
  coefficients, root-zone soil water).
- *Evaluation:* the model is tested on the most recent years only and compared with simple
  baselines, and the results are reported whichever way they fall.
"""
)

st.subheader("Data sources")
entries = manifest.load(common.ROOT / manifest.DEFAULT_PATH)
if entries:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Dataset": e.dataset,
                    "Provider": e.provider,
                    "Licence": e.licence,
                    "Coverage": e.coverage,
                    "Downloaded": e.downloaded_at,
                }
                for e in entries
            ]
        ),
        hide_index=True,
        width="stretch",
    )
else:
    st.caption("No datasets recorded yet.")

st.subheader("Limitations")
st.markdown(
    """
- Groundwater wells are unevenly spread; districts with too few wells show *insufficient data*.
- Weather for fields comes from coarse (about 50 km) satellite and reanalysis data.
- Scenario values outside the range seen in the data are clamped, and the app says so.
"""
)

st.markdown(
    f'<div class="hs-note"><b>Disclaimer.</b> {common.DISCLAIMER}</div>', unsafe_allow_html=True
)
st.markdown(" ")
st.caption(f"Build {common.build_id()}")
