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
