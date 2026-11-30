"""AC-78: a field request writes its coordinates to no log, no file and no link."""

import io
import json
import logging
import urllib.request
from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.test_app_smoke import artefacts  # noqa: F401 (fixture)
from tests.test_field_soil import grid
from tests.test_season import GEO, climatology
from tests.test_weather import payload

ROOT = Path(__file__).resolve().parents[1]
LAT, LON = 17.0537, 78.0519  # distinctive values to search for
SECRETS = ("17.0537", "78.0519", "17.05", "78.05")


def test_ac_78_field_coordinates_are_not_logged_or_stored(
    artefacts,  # noqa: F811
    monkeypatch,
    caplog,
    capfd,
    tmp_path,
):
    (artefacts / "districts.geojson").write_text(json.dumps(GEO), encoding="utf-8")
    grid().assign(sand=30.0, silt=35.0, clay=35.0).to_parquet(artefacts / "soil_grid.parquet")
    climatology().to_parquet(artefacts / "power_climatology.parquet")
    before = {p: p.stat().st_mtime for p in artefacts.rglob("*") if p.is_file()}
    requested = []

    def fake_urlopen(req, timeout=30):  # the real weather client runs; only the network is fake
        requested.append(req.full_url)
        return io.BytesIO(json.dumps(payload()).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    workdir = tmp_path / "cwd"  # empty working folder (the artefacts fixture uses tmp_path)
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    caplog.set_level(logging.DEBUG)  # every logger, every level

    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=120).run()
    at.number_input(key="field_lat").set_value(LAT)
    at.number_input(key="field_lon").set_value(LON)
    at.button[0].click().run()
    assert not at.exception
    assert any(m.label == "Field stress" for m in at.metric)  # the request really ran
    assert requested, "the weather client was called"

    out, err = capfd.readouterr()
    for secret in SECRETS:
        assert secret not in caplog.text, f"{secret} in logs"
        assert secret not in out and secret not in err, f"{secret} printed"
        assert all(secret not in str(v) for v in at.query_params.values()), "in the link"
    # The weather service receives only a 0.1 degree location (about 11 km).
    assert "latitude=17.1" in requested[0] and "longitude=78.1" in requested[0]
    # No new or changed files anywhere the app can write.
    after = {p: p.stat().st_mtime for p in artefacts.rglob("*") if p.is_file()}
    assert after == before
    assert not any(p.is_file() for p in workdir.rglob("*"))
