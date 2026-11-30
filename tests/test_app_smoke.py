"""The app pages render without errors (with and without exported artefacts)."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from hydrosense.app import common

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    "streamlit_app.py",
    "hydrosense/app/views/map.py",
    "hydrosense/app/views/district.py",
    "hydrosense/app/views/about.py",
    "hydrosense/app/views/compare.py",
]


@pytest.fixture
def artefacts(tmp_path, monkeypatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "district_id": "TG-hyderabad",
                    "name": "Hyderabad",
                    "state": "Telangana",
                    "area_km2": 217.0,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[78.4, 17.3], [78.5, 17.3], [78.5, 17.4], [78.4, 17.3]]],
                },
            }
        ],
    }
    (tmp_path / "districts.geojson").write_text(json.dumps(geo), encoding="utf-8")
    import pandas as pd

    pd.DataFrame(
        {
            "district_id": "TG-hyderabad",
            "water_year": [2015, 2015, 2016],
            "season": ["pre", "post", "pre"],
            "median_depth_m": [9.0, 6.5, 9.8],
            "n_wells": [12, 12, 13],
        }
    ).to_parquet(tmp_path / "history_levels.parquet")
    pd.DataFrame(
        {
            "district_id": "TG-hyderabad",
            "season": ["pre", "post"],
            "n_wells": [6, 2],
            "n_years": [28, 9],
            "first_year": [1994, 2016],
            "last_year": [2024, 2025],
            "sen_slope_m_per_yr": [0.2, float("nan")],
            "mk_p": [0.01, float("nan")],
            "label": ["Falling water table", "Insufficient history"],
        }
    ).to_parquet(tmp_path / "trends.parquet")
    pd.DataFrame(
        {
            "district_id": "TG-hyderabad",
            "water_year": [2014, 2015],
            "window": "monsoon",
            "value": [600.0, 450.0],
            "normal": 650.0,
            "anomaly_pct": [-7.7, -30.8],
            "imd_category": ["Normal", "Deficient"],
        }
    ).to_parquet(tmp_path / "history_rain.parquet")
    pd.DataFrame(
        {
            "district_id": "TG-hyderabad",
            "year": [2024, 2025],
            "soe_pct": [97.1, 98.32],
            "derived_category": ["Critical", "Critical"],
            "extraction": [1.0, 1.0],
            "resource": [1.0, 1.0],
        }
    ).to_parquet(tmp_path / "official_soe.parquet")
    factors = json.dumps(
        [
            {
                "feature": "last_depth_m",
                "label": "Depth at the last reading",
                "value": 9.0,
                "effect_m": -0.5,
                "text": "Depth at the last reading (9.0 m) → shallower by 0.5 m",
            }
        ]
        * 3
    )
    pd.DataFrame(
        {
            "district_id": "TG-hyderabad",
            "water_year": 2025,
            "season": "pre",
            "scenario": ["baseline", "minus20", "plus20"],
            "last_depth_m": 9.0,
            "window_rain_mm": [90.0, 72.0, 108.0],
            "window_rain_anomaly_pct": [0.0, -20.0, 20.0],
            "q10": [0.5, 0.8, 0.3],
            "q50": [1.5, 1.8, 1.3],
            "q90": [2.5, 2.8, 2.3],
            "level_q10": [9.5, 9.8, 9.3],
            "level_q50": [10.5, 10.8, 10.3],
            "level_q90": [11.5, 11.8, 11.3],
            "pss_percentile": [60.0, 80.0, 50.0],
            "pss_class": ["Normal", "Moderate", "Normal"],
            "top_factors": factors,
            "model_version": "test",
        }
    ).to_parquet(tmp_path / "predictions.parquet")
    soe = pd.read_parquet(tmp_path / "official_soe.parquet")
    soe = soe.assign(
        total_units=16,
        safe=0,
        semi_critical=1,
        critical=7,
        over_exploited=8,
        saline=0,
        share_critical_oe=15 / 16,
    )
    soe.to_parquet(tmp_path / "official_soe.parquet")
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_without_artefacts(page, tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path / "missing"))
    at = AppTest.from_file(str(ROOT / page), default_timeout=30).run()
    assert not at.exception


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_with_artefacts(page, artefacts):
    at = AppTest.from_file(str(ROOT / page), default_timeout=30).run()
    assert not at.exception


def test_about_page_shows_disclaimer_and_build(artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/about.py"), default_timeout=30).run()
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert common.DISCLAIMER in text
    assert "Build" in text


def test_build_id_falls_back_to_dev(tmp_path):
    assert common.build_id(tmp_path / "nope.json") == "dev"
    f = tmp_path / "build.json"
    f.write_text('{"build": "20261129T120000"}', encoding="utf-8")
    assert common.build_id(f) == "20261129T120000"


def test_district_page_shows_trend_and_official_soe(artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/district.py"), default_timeout=30).run()
    assert not at.exception
    metric_values = [m.value for m in at.metric]
    assert "Falling water table" in metric_values
    assert "Insufficient history" in metric_values
    assert any("Stage of extraction" in str(df.value.columns.tolist()) for df in at.dataframe)


def test_every_map_layer_renders(artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/map.py"), default_timeout=30).run()
    layers = at.radio[0].options
    assert len(layers) == 4
    for layer in layers:
        at.radio[0].set_value(layer).run()
        assert not at.exception, layer


def test_district_page_shows_next_season_prediction(artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/district.py"), default_timeout=30).run()
    assert not at.exception
    values = [m.value for m in at.metric]
    assert "10.5 m" in values and "Normal" in values
    assert any("Scenario" in df.value.columns for df in at.dataframe)


@pytest.fixture
def field_artefacts(artefacts, monkeypatch):
    from tests.test_field_soil import grid
    from tests.test_season import GEO, climatology, observed_fetch

    (artefacts / "districts.geojson").write_text(json.dumps(GEO), encoding="utf-8")
    grid().assign(sand=30.0, silt=35.0, clay=35.0).to_parquet(artefacts / "soil_grid.parquet")
    climatology().to_parquet(artefacts / "power_climatology.parquet")
    from hydrosense.field import weather

    monkeypatch.setattr(weather, "fetch_daily", observed_fetch())
    return artefacts


def test_field_planner_renders_without_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path / "missing"))
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=30).run()
    assert not at.exception


def test_field_planner_calculates_a_field(field_artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=60).run()
    at.number_input[0].set_value(17.05)
    at.number_input[1].set_value(78.05)
    at.button[0].click().run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Field stress" in labels and "Crop water need (ETc)" in labels


def test_field_planner_rejects_a_point_outside(field_artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=60).run()
    at.number_input[0].set_value(19.9)
    at.number_input[1].set_value(84.7)
    at.button[0].click().run()
    assert not at.exception
    assert any("outside" in e.value for e in at.error)


def test_field_planner_shows_suggestions_plan_and_tips(field_artefacts):
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=120).run()
    at.number_input[0].set_value(17.05)
    at.number_input[1].set_value(78.05)
    next(s for s in at.selectbox if s.label == "Irrigation").set_value("flood")
    at.button[0].click().run()
    assert not at.exception
    headers = [h.value for h in at.subheader]
    assert "Lower-water crops for this field" in headers
    assert "One-year plan" in headers and "Water-saving tips" in headers
    plan_pickers = [s for s in at.selectbox if s.key and s.key.startswith("plan_")]
    assert plan_pickers
    plan_pickers[0].set_value(plan_pickers[0].options[-1]).run()  # swap a crop: page reruns
    assert not at.exception
    assert any(m.label == "Your plan: irrigation for the year" for m in at.metric)
