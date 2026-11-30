"""AC-53: crop vs crop for a field and the Compare page."""

import datetime as dt
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from hydrosense.field import compare, season
from tests.test_app_smoke import artefacts, field_artefacts  # noqa: F401 (fixtures)
from tests.test_field_soil import grid as soil_grid
from tests.test_scenario_page import scenario_artefacts, trained  # noqa: F401 (fixtures)
from tests.test_season import GEO, climatology, observed_fetch

ROOT = Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 11, 29)


def test_ac_53_crop_vs_crop_equals_separate_field_runs():
    calls = []
    table = compare.compare_crops(
        17.05,
        78.05,
        ["Maize", "Rice"],
        "kharif",
        "flood",
        2.0,
        geo=GEO,
        soil_grid=soil_grid(),
        climatology=climatology(),
        predictions=None,
        today=TODAY,
        fetch=observed_fetch(calls=calls),
    )
    assert list(table["crop"]) == ["Maize", "Rice"]
    for row in table.itertuples():
        single = season.run_field(
            season.FieldRequest(17.05, 78.05, row.crop, row.sowing, "flood", "groundwater", 2.0),
            geo=GEO,
            soil_grid=soil_grid(),
            climatology=climatology(),
            predictions=None,
            today=TODAY,
            fetch=observed_fetch(),
        )
        assert row.need_mm == pytest.approx(single.gross_irrigation_mm)
        assert row.volume_m3 == pytest.approx(single.volume_m3)
    assert len(calls) <= 1  # one shared download (none needed: the season is in the future)


def test_ac_53_compare_page(scenario_artefacts):  # noqa: F811
    import pandas as pd

    pd.DataFrame(
        {
            "district_id": ["TG-x", "TG-x", "TG-m", "TG-m"],
            "water_year": [2023, 2024, 2023, 2024],
            "season": "pre",
            "median_depth_m": [9.0, 9.5, 6.0, 6.2],
            "n_wells": 10,
        }
    ).to_parquet(scenario_artefacts / "history_levels.parquet")
    pred = pd.read_parquet(scenario_artefacts / "predictions.parquet")
    pred.assign(district_id="TG-x").to_parquet(scenario_artefacts / "predictions.parquet")
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/compare.py"), default_timeout=120)
    at.query_params["districts"] = "TG-x,TG-m"
    at.run()
    assert not at.exception
    assert at.multiselect(key="cmp_districts").value == ["TG-x", "TG-m"]
    assert at.multiselect(key="cmp_districts").max_selections == 3
    tables = [df.value for df in at.dataframe]
    nxt = next(t for t in tables if "Same season last year" in t.columns)
    assert {"Predicted change", "Normal (1991–2020)"} <= set(nxt.columns)
    at.multiselect(key="cmp_crops").set_value(["Maize", "Rice"]).run()
    at.button(key="cmp_run").click().run()
    assert not at.exception
    crops = next(t for t in (df.value for df in at.dataframe) if "Crop" in t.columns)
    assert list(crops["Crop"]) == ["Maize", "Rice"]
