"""Scenarios: baseline next to a "what if" for a district and a field (spec 8, AC-47 to AC-52).

Every lever lives in the page address (query parameters), so a copied link reproduces the
scenario. The field is a typical field at the district's centre, so no one's own coordinates go
into a link.
"""

import datetime as dt
from urllib.parse import urlencode

import pandas as pd
import streamlit as st

from hydrosense.app import common
from hydrosense.domain import insights
from hydrosense.domain import scenario as sc
from hydrosense.field import catalogue
from hydrosense.field import scenario as fs
from hydrosense.models import scenario as ms

SAME = "Same as baseline"
PREFIX = "scn_"

common.header(
    "Scenarios",
    "What if the season turns out differently?",
    "Change rainfall, temperature, crop, irrigation method or sowing date and compare with the "
    "baseline: normal weather and your current plan.",
)
st.markdown(f'<div class="hs-note">{common.DISCLAIMER}</div>', unsafe_allow_html=True)

geo = common.load_districts()
grid = common.load_table("soil_grid.parquet")
clim = common.load_table("power_climatology.parquet")
points = common.load_table("district_points.parquet")
if geo is None or grid is None or clim is None or points is None:
    st.info("Scenario data has not been exported yet. Run `hydro export`.")
    common.footer()
    st.stop()

rows = common.load_table("scenario_rows.parquet")
ranges = common.load_table("model/training_ranges.parquet")
base_changes = common.load_table("scenario_base_changes.parquet")
model = common.load_model()
district_ready = all(x is not None for x in (rows, ranges, base_changes, model))

props = pd.DataFrame([f["properties"] for f in geo["features"]]).sort_values(["state", "name"])
labels = {r.district_id: f"{r.name} ({r.state})" for r in props.itertuples()}
ids = list(labels)
suitability = catalogue.load_suitability()
by_season = fs.crops_by_season(suitability)
target_season = "rabi" if rows is not None and (rows["season"] == "pre").any() else "kharif"

# Restore the scenario from the link once per session (AC-51).
if f"{PREFIX}loaded" not in st.session_state:
    s0 = sc.from_query(
        st.query_params.to_dict(),
        districts=ids,
        crops_by_season=by_season,
        default_district=ids[0],
        default_season=target_season,
    )
    st.session_state.update(
        {
            f"{PREFIX}district": s0.district,
            f"{PREFIX}season": s0.season,
            f"{PREFIX}crop": s0.crop,
            f"{PREFIX}irr": s0.irrigation,
            f"{PREFIX}area": s0.area_ha,
            f"{PREFIX}rain": s0.rain_pct,
            f"{PREFIX}temp": s0.temp_c,
            f"{PREFIX}scrop": s0.scenario_crop or SAME,
            f"{PREFIX}sirr": s0.scenario_irrigation or SAME,
            f"{PREFIX}shift": s0.shift_days,
            f"{PREFIX}loaded": True,
        }
    )

left, right = st.columns(2, gap="large")
with left:
    st.markdown("**Baseline: your plan with normal weather**")
    district = st.selectbox("District", ids, key=f"{PREFIX}district", format_func=labels.get)
    season_name = st.radio(
        "Season", sc.SEASONS, key=f"{PREFIX}season", horizontal=True, format_func=str.title
    )
    crops = by_season[season_name]
    if st.session_state[f"{PREFIX}crop"] not in crops:
        st.session_state[f"{PREFIX}crop"] = "Maize" if "Maize" in crops else crops[0]
    if st.session_state[f"{PREFIX}scrop"] not in [SAME, *crops]:
        st.session_state[f"{PREFIX}scrop"] = SAME
    crop = st.selectbox("Crop", crops, key=f"{PREFIX}crop")
    irrigation = st.selectbox("Irrigation", sc.IRRIGATION, key=f"{PREFIX}irr")
    area = st.number_input(
        "Field area (hectares)",
        sc.AREA_HA[0],
        sc.AREA_HA[1],
        step=sc.AREA_HA[2],
        key=f"{PREFIX}area",
    )
with right:
    st.markdown("**Scenario levers**")
    rain = st.slider(
        "Rainfall change",
        sc.RAIN_PCT[0],
        sc.RAIN_PCT[1],
        step=sc.RAIN_PCT[2],
        key=f"{PREFIX}rain",
        format="%+d%%",
        help="Applied to the groundwater model's rainfall window and to the field's days still "
        "to come.",
    )
    temp = st.slider(
        "Temperature change (°C)",
        sc.TEMP_C[0],
        sc.TEMP_C[1],
        step=sc.TEMP_C[2],
        key=f"{PREFIX}temp",
        format="+%.1f",
        help="Added to daily maximum and minimum temperature; humidity is held constant.",
    )
    scrop = st.selectbox("Crop in the scenario", [SAME, *crops], key=f"{PREFIX}scrop")
    sirr = st.selectbox("Irrigation in the scenario", [SAME, *sc.IRRIGATION], key=f"{PREFIX}sirr")
    shift = st.slider(
        "Sowing date shift (days from the usual date)",
        sc.SOWING_SHIFT_DAYS[0],
        sc.SOWING_SHIFT_DAYS[1],
        step=sc.SOWING_SHIFT_DAYS[2],
        key=f"{PREFIX}shift",
    )

state = sc.ScenarioState(
    district=district,
    season=season_name,
    crop=crop,
    irrigation=irrigation,
    area_ha=float(area),
    rain_pct=int(rain),
    temp_c=float(temp),
    scenario_crop=None if scrop in (SAME, crop) else scrop,
    scenario_irrigation=None if sirr in (SAME, irrigation) else sirr,
    shift_days=int(shift),
)
params = sc.to_query(state)
st.query_params.from_dict(params)
st.caption(
    "Share this scenario: the page address now holds every lever "
    f"(`?{urlencode(params)}`). The field is a typical field at the district centre."
)


def _diff(value: float, unit: str, digits: int = 0, words: tuple[str, str] | None = None) -> str:
    if abs(value) < 0.5 * 10**-digits:
        return "no change"
    text = f"{value:+.{digits}f} {unit}".strip()
    if words:
        text += f" ({words[0] if value > 0 else words[1]})"
    return text


# Groundwater ---------------------------------------------------------------------------------
st.subheader(f"Groundwater: {labels[district]}")
if not district_ready:
    st.info("The district model has not been exported yet, so only the field is compared.")
    base_pss = scen_pss = None
    depth = None
else:
    b = ms.run_district(model, rows, ranges, base_changes, district, 0, 0.0)
    s = ms.run_district(model, rows, ranges, base_changes, district, state.rain_pct, state.temp_c)
    if b is None:
        st.info(
            "Insufficient data: the latest reading in this district has fewer than 3 wells, so "
            "there is no groundwater prediction. The field comparison below still works."
        )
        base_pss = scen_pss = "Insufficient data"
        depth = None
    else:
        bp, sp = b.prediction, s.prediction
        base_pss, scen_pss = bp["pss_class"], sp["pss_class"]
        st.caption(f"Predicted reading: {common.season_label(b.water_year, b.season)}")
        depth = ms.depth_difference(b, s)
        table = pd.DataFrame(
            [
                (
                    "Rainfall in the window",
                    f"{bp['window_rain_mm']:.0f} mm (normal)",
                    f"{sp['window_rain_mm']:.0f} mm ({s.rain_pct_used:+.0f}%)",
                    _diff(sp["window_rain_mm"] - bp["window_rain_mm"], "mm"),
                ),
                (
                    "Predicted depth (median)",
                    f"{bp['level_q50']:.2f} m",
                    f"{sp['level_q50']:.2f} m",
                    _diff(depth, "m", 2, ("deeper", "shallower")),
                ),
                (
                    "80% range",
                    f"{bp['level_q10']:.1f}–{bp['level_q90']:.1f} m",
                    f"{sp['level_q10']:.1f}–{sp['level_q90']:.1f} m",
                    "",
                ),
                ("Stress class", base_pss, scen_pss, ms.class_change(b, s)),
            ],
            columns=["", "Baseline", "Scenario", "Difference"],
        )
        c1, c2, c3 = st.columns(3)
        c1.metric(
            "Baseline depth",
            f"{bp['level_q50']:.1f} m",
            help=f"80% range {bp['level_q10']:.1f}–{bp['level_q90']:.1f} m below ground.",
        )
        c2.metric(
            "Scenario depth",
            f"{sp['level_q50']:.1f} m",
            _diff(depth, "m", 2),
            delta_color="inverse" if abs(depth) >= 0.005 else "off",
            help=f"80% range {sp['level_q10']:.1f}–{sp['level_q90']:.1f} m below ground.",
        )
        c3.metric("Stress class (scenario)", scen_pss, help=f"Baseline: {base_pss}.")
        st.dataframe(table, hide_index=True, width="stretch")
        for note in b.notices + s.notices:
            st.info(note)
        if s.top_factors:
            st.markdown(
                "**Main factors in the scenario**\n"
                + "\n".join(f"- {f['text']}" for f in s.top_factors)
            )


# Field ---------------------------------------------------------------------------------------
@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _pair(state, lat, lon, base_pss, scen_pss, today, _geo, _grid, _clim):
    return fs.run_pair(
        state,
        lat,
        lon,
        geo=_geo,
        soil_grid=_grid,
        climatology=_clim,
        baseline_pss=base_pss,
        scenario_pss=scen_pss,
        today=today,
    )


today = dt.date.today()
year = sc.season_year(season_name, today)
season_text = f"{season_name.title()} {year}" + (
    f"–{(year + 1) % 100:02d}" if season_name == "rabi" else ""
)
st.subheader(f"A field in {labels[district].split(' (')[0]}: {season_text}")
pt = points[points.district_id == district]
if pt.empty:
    st.info("No field location is available for this district.")
    common.footer()
    st.stop()
lat, lon = float(pt["lat"].iloc[0]), float(pt["lon"].iloc[0])
with st.spinner("Running the water balance for the baseline and the scenario..."):
    pair = _pair(state, lat, lon, base_pss, scen_pss, today, geo, grid, clim)
fb, fsn = pair.baseline, pair.scenario
if not fb.ok or not fsn.ok:
    st.error(fb.message or fsn.message)
    common.footer()
    st.stop()
rb, rs = pair.baseline_request, pair.scenario_request
need_b, need_s = fs.irrigation_mm(fb, rb), fs.irrigation_mm(fsn, rs)
vol_b = fb.volume_m3 if rb.irrigation != "rain-fed" else None
vol_s = fsn.volume_m3 if rs.irrigation != "rain-fed" else None


def _need_label(req) -> str:
    return "irrigation to apply" if req.irrigation != "rain-fed" else "short of need (rain-fed)"


def _m3(v) -> str:
    return f"{v:,.0f} m³" if v is not None else "— (rain-fed)"


field_table = pd.DataFrame(
    [
        ("Crop", fb.crop, fsn.crop, "same" if fb.crop == fsn.crop else "changed"),
        (
            "Irrigation",
            rb.irrigation,
            rs.irrigation,
            "same" if rb.irrigation == rs.irrigation else "changed",
        ),
        (
            "Sowing date",
            f"{rb.sowing:%d %b %Y}",
            f"{rs.sowing:%d %b %Y}",
            _diff((rs.sowing - rb.sowing).days, "days"),
        ),
        (
            "Rain in the season",
            f"{fb.rain_mm:.0f} mm",
            f"{fsn.rain_mm:.0f} mm",
            _diff(fsn.rain_mm - fb.rain_mm, "mm"),
        ),
        (
            "Crop water need (ETc)",
            f"{fb.etc_mm:.0f} mm",
            f"{fsn.etc_mm:.0f} mm",
            _diff(fsn.etc_mm - fb.etc_mm, "mm"),
        ),
        (
            "Rain-fed deficit",
            f"{fb.deficit_ratio:.0%}",
            f"{fsn.deficit_ratio:.0%}",
            _diff(100 * (fsn.deficit_ratio - fb.deficit_ratio), "points"),
        ),
        (
            "Water need",
            f"{need_b:.0f} mm ({_need_label(rb)})",
            f"{need_s:.0f} mm ({_need_label(rs)})",
            _diff(need_s - need_b, "mm", 0, ("more", "less")),
        ),
        (
            f"Water for {state.area_ha:g} ha",
            _m3(vol_b),
            _m3(vol_s),
            _diff(vol_s - vol_b, "m³", 0, ("more", "less"))
            if vol_b is not None and vol_s is not None
            else "",
        ),
        (
            "Field stress",
            fb.stress_class,
            fsn.stress_class,
            "no change"
            if fb.stress_class == fsn.stress_class
            else f"{fb.stress_class} → {fsn.stress_class}",
        ),
    ],
    columns=["", "Baseline", "Scenario", "Difference"],
)
f1, f2, f3 = st.columns(3)
f1.metric(
    "Baseline water need",
    f"{need_b:.0f} mm",
    help=f"{fb.crop}, {rb.irrigation}, sown {rb.sowing:%d %b}.",
)
f2.metric(
    "Scenario water need",
    f"{need_s:.0f} mm",
    _diff(need_s - need_b, "mm"),
    delta_color="inverse" if abs(need_s - need_b) >= 0.5 else "off",
    help=f"{fsn.crop}, {rs.irrigation}, sown {rs.sowing:%d %b}.",
)
f3.metric("Field stress (scenario)", fsn.stress_class, help=f"Baseline: {fb.stress_class}.")
st.dataframe(field_table, hide_index=True, width="stretch")
if fsn.split_date and fsn.split_date > rs.sowing:
    st.caption(
        f"Observed weather until {fsn.split_date - dt.timedelta(days=1):%d %b %Y}; rainfall and "
        "temperature changes apply only to the days after that."
    )
st.markdown(
    "**In short:** "
    + insights.scenario(
        state.rain_pct,
        state.temp_c,
        depth,
        base_pss,
        scen_pss,
        need_s - need_b,
        district_ok=depth is not None,
    )
)
for note in dict.fromkeys(fb.notices + fsn.notices):
    st.warning(note)

common.footer()
