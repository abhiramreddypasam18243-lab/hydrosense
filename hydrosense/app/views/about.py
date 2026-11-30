"""About and data page: method summary, sources, licences, attributions, limitations, disclaimer
and the data snapshot date (AC-60)."""

import pandas as pd
import streamlit as st

from hydrosense.app import common
from hydrosense.pipeline import manifest

common.header(
    "About",
    "About HydroSense and its data",
    "How the predictions are made, where the data comes from, and what the limits are.",
)

# Data snapshot ---------------------------------------------------------------------------------
entries = manifest.load(common.ROOT / manifest.DEFAULT_PATH)
levels = common.load_table("history_levels.parquet")
snapshot = []
if levels is not None and not levels.empty:
    bench = levels[levels.season.isin(["pre", "post"])]
    order = bench.water_year * 2 + (bench.season == "pre").astype(int)
    last = bench.loc[order.idxmax()]
    latest = common.season_label(int(last.water_year), last.season)
    snapshot.append(f"latest groundwater reading used: **{latest}**")
if entries:
    snapshot.append(f"data downloaded up to **{max(e.downloaded_at for e in entries)[:10]}**")
snapshot.append(f"build **{common.build_id()}**")
st.markdown("**Data snapshot:** " + "; ".join(snapshot) + ".")

st.subheader("How it works")
st.markdown(
    """
- **District groundwater model.** For each district, gradient-boosted trees (LightGBM, one model
  for May and one for November) predict the change in groundwater depth between CGWB's last
  reading and the next one. The 80% range comes from the model's errors on past years it did not
  see. More rain can never predict deeper water, and a warmer season can never predict shallower
  water (monotonic constraints). Key factors are SHAP values.
- **Rainfall is a scenario.** Next season's rain is unknown, so the baseline assumes normal
  (1991–2020) rainfall; the Scenarios page lets you change it, limited to the range the model
  saw in training.
- **Stress class.** Where the predicted seasonal change falls among the district's own changes
  for that season in 1991–2020: Normal (below the 70th percentile), Moderate (70–85),
  High (85–95), Severe (95 and above). The official CGWB category is shown separately, from
  CGWB's own assessments.
- **Trends.** Regional Kendall test over wells with at least 10 years of readings; each well is
  compared only with itself.
- **Field planner.** The FAO-56 daily soil-water balance: Penman–Monteith reference
  evapotranspiration from NASA POWER weather, crop coefficients and rooting depths from FAO-56,
  soil water from SoilGrids. Irrigation need is the smallest amount that keeps the crop free of
  water stress.
- **Crop suggestions.** Crops that suit the season (MIRCA2000), the soil and the temperature
  (FAO EcoCrop), ranked by the irrigation they would need.
- **Evaluation.** The model is tuned on validation years and tested once on the three most
  recent complete years, against persistence and climatology baselines (see the Evaluation
  page).
"""
)

st.subheader("Data sources, licences and attribution")
if entries:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Dataset": e.dataset,
                    "Provider": e.provider,
                    "Licence and attribution": e.licence,
                    "Coverage": e.coverage,
                    "Source": e.url,
                    "Downloaded": e.downloaded_at[:10],
                }
                for e in entries
            ]
        ),
        hide_index=True,
        width="stretch",
    )
else:
    st.caption("No datasets recorded yet.")

st.markdown(
    """
**Reference data and methods**
- Allen, R.G., Pereira, L.S., Raes, D. and Smith, M. (1998). *Crop evapotranspiration.* FAO
  Irrigation and Drainage Paper 56: reference ET, Tables 11, 12, 19 and 22.
- Brouwer, C., Prins, K. and Heibloem, M. (1989). *Irrigation Scheduling.* FAO Irrigation Water
  Management Training Manual 4, Annex I, Table 8 (field application efficiencies).
- FAO EcoCrop database, UKCEH copy (OGL-UK-3.0, Zenodo 10.5281/zenodo.10843625), cross-checked
  with the Recocrop copy (R. Hijmans, GPL-3).
- Portmann, F.T., Siebert, S. and Döll, P. (2010). MIRCA2000 cropping calendars (Zenodo 7422506,
  CC BY 4.0).
- Pai, D.S. et al. (2014). IMD 0.25° gridded daily rainfall for India.
- Helsel, D.R. and Frans, L.M. (2006). Regional Kendall test for trend.
- CGWB (2020). Master Plan for Artificial Recharge to Groundwater in India.
- Machado, G.M., Oliveira, M.M. and Fernandes, L.A.F. (2009). Colour-vision-deficiency simulation
  used to check the map colours.
- District boundaries: Local Government Directory (Ministry of Panchayati Raj), 2022 district set.
"""
)

st.subheader("Limitations")
st.markdown(
    """
- **Data gaps.** CGWB has no May 2020 targets, no readings for water year 2020 and no
  November 2021 targets; districts with fewer than 3 wells read show *insufficient data*.
- **Changing well network.** Since 2023 nearly all readings come from newer telemetry
  borewells, so depths are compared as changes on the same wells, not as raw depths.
- **Forecasts assume normal rainfall.** The real next season can differ; use the Scenarios page.
  Scenario values beyond the range seen in training are limited, and the app says so.
- **Coarse weather.** Field weather comes from NASA POWER (about 50 km cells).
- **Paddy.** FAO-56 does not include water for puddling, standing water and percolation, so the
  paddy need is underestimated.
- **Surface water** (canals, tanks, reservoirs) is not modelled.
- **Boundaries.** 26 Andhra Pradesh districts (2022 set) and 33 Telangana districts; the two AP
  districts created in December 2025 are not in any open boundary file yet. The map shows only
  the two pilot states.
- **District averages** hide stressed mandals; the official layer shows the share of critical
  and over-exploited mandals for that reason.
- **Trend p-values** treat wells as independent, so they are somewhat optimistic.
"""
)

st.markdown(
    f'<div class="hs-note"><b>Disclaimer.</b> {common.DISCLAIMER}</div>', unsafe_allow_html=True
)
st.markdown(" ")
st.caption(f"Build {common.build_id()}")
