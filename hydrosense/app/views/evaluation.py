"""Evaluation page: the frozen run's results and the model version (spec 9, AC-59, AC-76)."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from hydrosense.app import common

common.header(
    "Evaluation",
    "How good are the predictions?",
    "The district model was tuned on validation years, frozen, and then tested once on the most "
    "recent complete years. It is compared with two simple baselines on exactly the same rows.",
)

ev = common.load_json("evaluation.json")
if not ev or "test_results" not in ev:
    st.info(
        "The evaluation has not been run yet (`hydro evaluate tune`, then `hydro evaluate test`)."
    )
    common.footer()
    st.stop()

frozen, res = ev["frozen"], ev["test_results"]
s = res["scores"]
years = ", ".join(str(y) for y in res["test_years"])
split = frozen["split"]
st.markdown(
    f"**Frozen configuration** `{frozen['hash'][:12]}` (frozen {frozen['frozen_at'][:10]}, tested "
    f"{res['tested_at'][:10]}) · **deployed model** `{ev.get('model_version', 'unknown')}` · "
    f"training years {split['train'][0]}–{split['train'][-1]}, validation "
    f"{', '.join(map(str, split['val']))}, **test water years {years}** "
    f"({s['rows']} district-seasons in {s['districts']} districts)."
)


def _ci(v, fmt="{:.2f}") -> str:
    return f"{fmt.format(v[0])} ({fmt.format(v[1])} to {fmt.format(v[2])})"


st.subheader("Errors on the test years")
names = {
    "persistence": "Persistence (same change as last year)",
    "climatology": "Climatology (district's average change)",
    "conditional": "Model, conditional (observed rainfall)",
    "forecast": "Model, forecast (normal rainfall)",
}
st.dataframe(
    pd.DataFrame(
        [
            {
                "System": label,
                "MAE (m), 95% interval": _ci(s[k]["mae"]),
                "RMSE (m), 95% interval": _ci(s[k]["rmse"]),
                "Skill vs persistence": _ci(s[k]["skill_vs_persistence"])
                if "skill_vs_persistence" in s[k]
                else "—",
                "80% range coverage": f"{s[k]['coverage_80']:.2f}"
                if "coverage_80" in s[k]
                else "—",
            }
            for k, label in names.items()
        ]
    ),
    hide_index=True,
    width="stretch",
)
fig = go.Figure()
for k, label in names.items():
    est, lo, hi = s[k]["mae"]
    fig.add_trace(
        go.Bar(
            x=[est],
            y=[label],
            orientation="h",
            error_x=dict(type="data", symmetric=False, array=[hi - est], arrayminus=[est - lo]),
            marker_color="#0E7490" if k in ("conditional", "forecast") else "#9FB3BE",
            showlegend=False,
            hovertemplate=f"{label}: %{{x:.2f}} m (95% {lo:.2f}–{hi:.2f})<extra></extra>",
        )
    )
fig.update_layout(
    height=260,
    margin=dict(l=0, r=0, t=10, b=0),
    xaxis_title="Mean absolute error of the predicted depth (m)",
    yaxis=dict(autorange="reversed"),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
)
st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
st.caption(
    "Intervals: 1,000 bootstrap resamples of whole districts (seed 42). The error of the predicted "
    "depth equals the error of the predicted change, because both start from the same last reading."
)

st.subheader("Hypotheses (decided before the test run)")
for key, h in res["hypotheses"].items():
    verdict = "Supported" if h["supported"] else "Not supported"
    if h["supported"]:
        verdict += (
            " (conclusive)"
            if h["conclusive"]
            else " (not conclusive: the interval crosses the line)"
        )
    value = h.get("skill") or h.get("climatology_minus_model_mae")
    st.markdown(f"**{key}: {verdict}.** {h['rule']} Result: {_ci(value)}.")

st.subheader("Stress classes")
c = s["classes"]
st.dataframe(
    pd.DataFrame(
        [
            {"System": names[k], "Macro-F1": f"{c[k]['macro_f1']:.2f}"}
            for k in ("conditional", "forecast", "persistence")
        ]
    ),
    hide_index=True,
    width="stretch",
)
pick = st.radio(
    "Confusion matrix",
    ["conditional", "forecast", "persistence"],
    horizontal=True,
    format_func=names.get,
)
st.dataframe(
    pd.DataFrame(
        c[pick]["confusion"],
        index=[f"Observed {x}" for x in c["labels"]],
        columns=[f"Predicted {x}" for x in c["labels"]],
    ),
    width="stretch",
)
st.caption(
    f"{c['rows']} test district-seasons with at least 10 past seasons to compare with. "
    "The observed "
    "class places the measured change in the district's own 1991–2020 changes."
)

if res.get("leave_regions_out"):
    st.subheader("Leaving whole regions out (training and validation years only)")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Held out": g["held_out"],
                    "Districts": g["districts"],
                    "Rows": g["rows"],
                    "Model MAE (m)": round(g["mae_model"], 2),
                    "Persistence MAE (m)": round(g["mae_persistence"], 2),
                    "Skill": round(g["skill_vs_persistence"], 2),
                }
                for g in res["leave_regions_out"]
            ]
        ),
        hide_index=True,
        width="stretch",
    )

if ev.get("field_check"):
    st.subheader("Field model vs published crop water needs")
    fc = pd.DataFrame(ev["field_check"])
    st.dataframe(
        fc.rename(
            columns={
                "crop": "Crop",
                "season": "Season",
                "location": "Location",
                "model_etc_mm": "Model ETc (mm)",
                "published_mm": "Published (mm)",
                "difference_pct": "Difference (%)",
                "fao_tm3_mm": "FAO TM3 range (mm)",
                "quantity": "Published quantity",
                "citation": "Source",
                "caveat": "Caveat",
            }
        )[
            [
                "Crop",
                "Season",
                "Location",
                "Model ETc (mm)",
                "Published (mm)",
                "Difference (%)",
                "FAO TM3 range (mm)",
                "Published quantity",
                "Source",
                "Caveat",
            ]
        ],
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "The model runs the district's 2005–2024 average weather with each crop's default sowing "
        "date. FAO TM3 = Brouwer and Heibloem (1986), Training Manual 3, Table 14. "
        "A finding, not a "
        "target."
    )

st.subheader("Limitations")
st.markdown(
    """
- **Data gaps:** water years 2019–2021 are incomplete, so they are in no set; the test years
  (2022–2024) cover fewer districts in 2023–2024 as the network moved to telemetry wells.
- **Changed network:** since 2023 nearly all readings are telemetry borewells; changes are
  measured on paired wells, but the test years are not like the training years in this respect.
- **Forecast mode** uses normal rainfall, so it shows real one-season-ahead skill; conditional
  mode assumes the rainfall scenario is right.
- **Coarse weather** for fields (NASA POWER, about 50 km); **paddy** water for puddling and
  ponding is not included; **boundaries** are the 2022 districts.
- **Scenarios** beyond the training range are limited (clamped), and the app says so.
"""
)
common.footer()
