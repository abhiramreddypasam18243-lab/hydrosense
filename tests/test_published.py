"""AC-77: field-model comparison with published crop water needs."""

import datetime as dt

import pandas as pd
import pytest

from hydrosense.field import catalogue, published, season, suggest
from tests.test_field_soil import grid as soil_grid
from tests.test_season import GEO, climatology


def test_ac_77_every_reference_row_is_cited_and_quoted():
    table = published.load()
    assert len(table) >= 3
    assert table["district_id"].nunique() >= 2  # at least 3 crop-region pairs
    for col in ("citation", "url", "quote", "method", "quantity"):
        assert table[col].notna().all() and (table[col].str.len() > 5).all(), col
    assert (table.published_min_mm <= table.published_max_mm).all()
    crops = {c.name for c in catalogue.load_crops()}
    assert set(table.crop) <= crops


def test_ac_77_check_runs_the_planner_balance_on_average_weather():
    table = pd.DataFrame(
        [
            {
                "crop": "Maize",
                "season": "kharif",
                "district_id": "TG-x",
                "location": "X",
                "published_min_mm": 500,
                "published_max_mm": 800,
                "quantity": "q",
                "citation": "c",
                "caveat": "",
            }
        ]
    )
    points = pd.DataFrame({"district_id": ["TG-x"], "lat": [17.05], "lon": [78.05]})
    out = published.run(
        points, geo=GEO, soil_grid=soil_grid(), climatology=climatology(), table=table
    )
    sowing = suggest.crop_sowing_date(catalogue.load_suitability()["Maize"], "kharif", 2025)
    direct = season.run_field(
        season.FieldRequest(17.05, 78.05, "Maize", sowing, "flood", "groundwater", 1.0),
        geo=GEO,
        soil_grid=soil_grid(),
        climatology=climatology(),
        predictions=None,
        today=dt.date(2025, 1, 1),
    )
    row = out.iloc[0]
    assert row.model_etc_mm == pytest.approx(round(direct.etc_mm, 1))
    assert row.difference_pct == pytest.approx(round(100 * (direct.etc_mm - 650) / 650, 1))
    assert row.fao_tm3_mm == "500–800"
