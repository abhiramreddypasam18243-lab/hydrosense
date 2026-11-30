"""AC-59: the Evaluation page shows the frozen run's results and the model version."""

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from hydrosense.models import district, split
from hydrosense.models import evaluate as ev
from tests.test_evaluate import base_changes, windows
from tests.test_model import synthetic_table

ROOT = Path(__file__).resolve().parents[1]
PAGE = str(ROOT / "hydrosense/app/views/evaluation.py")


def test_ac_59_page_without_results(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path))
    at = AppTest.from_file(PAGE, default_timeout=60).run()
    assert not at.exception
    assert any("has not been run" in i.value for i in at.info)


def test_ac_59_page_shows_the_frozen_run(tmp_path, monkeypatch):
    table = synthetic_table(600, seed=2)
    years = split.split_years(table)
    dev = table[~table.water_year.isin(years["test"])]
    frozen = ev.freeze(district.PARAMS, years, dev)
    result = ev.run_test(table, windows(table), base_changes(table, years), frozen)
    result["leave_regions_out"] = ev.leave_regions_out(dev, district.PARAMS, years)
    payload = {"frozen": frozen, "test_results": result, "model_version": "abc123def456"}
    (tmp_path / "evaluation.json").write_text(json.dumps(payload, default=str), encoding="utf-8")
    monkeypatch.setenv("HYDROSENSE_ARTEFACTS", str(tmp_path))
    at = AppTest.from_file(PAGE, default_timeout=60).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert frozen["hash"][:12] in text and "abc123def456" in text
    assert "H1:" in text and "H2:" in text
    errors = at.dataframe[0].value
    assert len(errors) == 4 and "MAE (m), 95% interval" in errors.columns
    headers = [h.value for h in at.subheader]
    assert "Leaving whole regions out (training and validation years only)" in headers
    assert "Limitations" in headers
