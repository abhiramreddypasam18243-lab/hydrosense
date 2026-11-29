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
