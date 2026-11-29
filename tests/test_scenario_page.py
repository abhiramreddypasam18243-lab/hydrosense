"""Scenarios page: levers, clamping notice, side-by-side tables, shareable link, determinism and
the disclaimer (AC-47 to AC-52, AC-79)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from hydrosense.app import common
from hydrosense.models import district as m
from hydrosense.models import forecast as fc
from tests.test_app_smoke import artefacts, field_artefacts  # noqa: F401 (fixtures)
from tests.test_forecast import inputs
from tests.test_model import synthetic_table
from tests.test_scenario import ranges_for

ROOT = Path(__file__).resolve().parents[1]
PAGE = str(ROOT / "hydrosense/app/views/scenarios.py")
PARAMS = {"district": "TG-x", "season": "kharif", "crop": "Maize", "irr": "flood", "rain": "-20"}


@pytest.fixture(scope="module")
def trained():
    return m.train(synthetic_table())


@pytest.fixture
def scenario_artefacts(field_artefacts, trained):  # noqa: F811
    import pandas as pd

    levels, changes, clim, cents = inputs()
    rename = {"TG-a": "TG-x", "TG-b": "TG-m"}
    levels, changes, clim, cents = (
        df.replace({"district_id": rename}) for df in (levels, changes, clim, cents)
    )
    rows, _ = fc.scenario_rows(levels, changes, clim, cents)
    rows.to_parquet(field_artefacts / "scenario_rows.parquet", index=False)
    fc.base_changes(changes).to_parquet(field_artefacts / "scenario_base_changes.parquet")
    pd.DataFrame(
        {"district_id": ["TG-x", "TG-m"], "lat": [17.05, 17.05], "lon": [78.05, 79.15]}
    ).to_parquet(field_artefacts / "district_points.parquet")
    entry = m.registry_entry(trained, synthetic_table(), {})
    m.save(trained, field_artefacts / "model", entry)
    ranges_for(rows, rain=(-30.0, 35.0), temp=(-1.0, 1.5)).to_parquet(
        field_artefacts / "model" / "training_ranges.parquet"
    )
    return field_artefacts


def run(params=None, timeout=120):
    at = AppTest.from_file(PAGE, default_timeout=timeout)
    for k, v in (params or {}).items():
        at.query_params[k] = v
    return at.run()


def tables(at):
    return [df.value.to_dict("records") for df in at.dataframe]


def test_scenarios_page_without_artefacts(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path / "missing"))
    at = AppTest.from_file(PAGE, default_timeout=30).run()
    assert not at.exception


def test_ac_47_levers_on_the_page(scenario_artefacts):
    at = run(PARAMS)
    assert not at.exception
    rain = at.slider(key="scn_rain")
    temp = at.slider(key="scn_temp")
    shift = at.slider(key="scn_shift")
    assert (rain.min, rain.max, rain.step) == (-40, 40, 5)
    assert (temp.min, temp.max, temp.step) == (0.0, 2.0, 0.5)
    assert (shift.min, shift.max) == (-30, 30)
    assert at.selectbox(key="scn_irr").options == ["rain-fed", "flood", "sprinkler", "drip"]
    assert "Rice" in at.selectbox(key="scn_scrop").options  # crop lever from the catalogue


def test_ac_48_page_shows_the_clamped_value(scenario_artefacts):
    at = run({**PARAMS, "rain": "-40", "temp": "2"})
    assert not at.exception
    notes = " ".join(i.value for i in at.info)
    assert "used -30.0%" in notes and "+1.50 °C (day)" in notes


def test_ac_49_side_by_side_with_differences(scenario_artefacts):
    at = run(PARAMS)
    assert not at.exception
    district_table, field_table = tables(at)
    rows = {r[""]: r for r in district_table}
    assert rows["Predicted depth (median)"]["Difference"].endswith(("(deeper)", "no change"))
    assert "Stress class" in rows
    frows = {r[""]: r for r in field_table}
    assert frows["Water need"]["Difference"].endswith("mm (more)")
    assert frows["Water for 1 ha"]["Difference"].endswith("m³ (more)")


def test_ac_51_link_reproduces_the_scenario(scenario_artefacts):
    at = run({**PARAMS, "temp": "0.5", "scrop": "Rice", "sirr": "drip", "shift": "7"})
    assert not at.exception
    assert at.slider(key="scn_rain").value == -20
    assert at.slider(key="scn_temp").value == 0.5
    assert at.slider(key="scn_shift").value == 7
    assert at.selectbox(key="scn_scrop").value == "Rice"
    link = {k: at.query_params[k] for k in at.query_params}
    again = run({k: v[0] if isinstance(v, list) else v for k, v in link.items()})
    assert tables(again) == tables(at)


def test_ac_51_moving_a_lever_updates_the_link(scenario_artefacts):
    at = run(PARAMS)
    at.slider(key="scn_rain").set_value(15).run()
    value = at.query_params["rain"]
    assert (value[0] if isinstance(value, list) else value) == "15"


@pytest.mark.parametrize(
    "page",
    [
        "hydrosense/app/views/map.py",
        "hydrosense/app/views/district.py",
        "hydrosense/app/views/scenarios.py",
    ],
)
def test_ac_52_same_inputs_same_outputs(page, scenario_artefacts):
    first = AppTest.from_file(str(ROOT / page), default_timeout=120).run()
    second = AppTest.from_file(str(ROOT / page), default_timeout=120).run()
    assert not first.exception
    assert tables(first) == tables(second)
    assert [x.value for x in first.metric] == [x.value for x in second.metric]
    assert [x.value for x in first.markdown] == [x.value for x in second.markdown]


def test_ac_79_disclaimer_on_scenarios_and_field_pages(scenario_artefacts):
    for page in ("hydrosense/app/views/scenarios.py", "hydrosense/app/views/field.py"):
        at = AppTest.from_file(str(ROOT / page), default_timeout=120).run()
        text = " ".join(x.value for x in at.markdown) + " ".join(x.value for x in at.caption)
        assert common.DISCLAIMER in text, page
