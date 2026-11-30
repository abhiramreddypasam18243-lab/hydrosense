"""Evaluation integrity and reporting (AC-70 to AC-76)."""

import numpy as np
import pandas as pd
import pytest

from hydrosense.domain import metrics as mt
from hydrosense.models import district, split
from hydrosense.models import evaluate as ev
from tests.test_model import synthetic_table

SMALL_GRID = [
    {"num_leaves": 7, "min_data_in_leaf": 20, "learning_rate": 0.05},
    {"num_leaves": 15, "min_data_in_leaf": 20, "learning_rate": 0.05},
]


@pytest.fixture(scope="module")
def table():
    return synthetic_table(600, seed=2)


@pytest.fixture(scope="module")
def years(table):
    return split.split_years(table)


def windows(table):
    rows = []
    for d in table.district_id.unique():
        rows.append((d, 2000, "monsoon", "rain", 700.0, 700.0))
        rows.append((d, 2000, "rabi", "rain", 90.0, 90.0))
    return pd.DataFrame(
        rows, columns=["district_id", "water_year", "window", "variable", "value", "normal"]
    )


def base_changes(table, years):
    t = table[table.water_year.isin(years["train"])]
    return t.rename(columns={"target_change_m": "paired_change_m"})[
        ["district_id", "season", "water_year", "paired_change_m"]
    ]


def test_ac_70_tuning_refuses_test_years(table, years):
    with pytest.raises(ev.TestYearsInTuning):
        ev.tune(table, years, SMALL_GRID)


def test_ac_70_tuning_picks_the_lowest_validation_error(table, years):
    dev = table[~table.water_year.isin(years["test"])]
    params, results = ev.tune(dev, years, SMALL_GRID)
    best = min(results, key=lambda r: r["val_mae"])
    assert params["num_leaves"] == best["num_leaves"]
    assert len(results) == 2


def test_ac_70_frozen_hash_detects_a_change(table, years):
    dev = table[~table.water_year.isin(years["test"])]
    frozen = ev.freeze(district.PARAMS, years, dev)
    ev.check_frozen(frozen)  # unchanged: fine
    assert frozen["hash"] == ev.freeze(district.PARAMS, years, dev)["hash"]
    tampered = {**frozen, "params": {**frozen["params"], "num_leaves": 63}}
    with pytest.raises(ValueError):
        ev.check_frozen(tampered)


def test_ac_70_test_run_trains_without_test_years(table, years, monkeypatch):
    dev = table[~table.water_year.isin(years["test"])]
    frozen = ev.freeze(district.PARAMS, years, dev)
    seen = []
    real = district.train

    def spy(rows, *a, **k):
        seen.append(set(rows["water_year"]))
        return real(rows, *a, **k)

    monkeypatch.setattr(district, "train", spy)
    result = ev.run_test(table, windows(table), base_changes(table, years), frozen)
    assert seen and not (seen[0] & set(years["test"]))
    assert result["frozen_hash"] == frozen["hash"]
    assert result["test_years"] == years["test"]


@pytest.fixture(scope="module")
def result(table, years):
    dev = table[~table.water_year.isin(years["test"])]
    frozen = ev.freeze(district.PARAMS, years, dev)
    return ev.run_test(table, windows(table), base_changes(table, years), frozen)


def test_ac_71_baselines_use_exactly_the_model_rows(table, years, result):
    test = table[table.water_year.isin(years["test"])].dropna(subset=["target_change_m"])
    dev = table[~table.water_year.isin(years["test"])]
    clim = ev.climatology(dev, test)
    ok = ~(np.isnan(test.change_last_year_m.to_numpy()) | np.isnan(clim))
    s = result["scores"]
    assert s["rows"] == int(ok.sum())
    y = test.target_change_m.to_numpy()[ok]
    assert s["persistence"]["mae"][0] == pytest.approx(
        mt.mae(y, test.change_last_year_m.to_numpy()[ok])
    )
    assert s["climatology"]["mae"][0] == pytest.approx(mt.mae(y, clim[ok]))


def test_climatology_is_the_training_mean_per_district_and_season():
    train = pd.DataFrame(
        {
            "district_id": ["a", "a", "a", "b"],
            "season": ["pre", "pre", "post", "pre"],
            "target_change_m": [1.0, 3.0, -2.0, 0.5],
        }
    )
    rows = pd.DataFrame({"district_id": ["a", "a", "c"], "season": ["pre", "post", "pre"]})
    got = ev.climatology(train, rows)
    assert got[:2].tolist() == [2.0, -2.0] and np.isnan(got[2])


def test_ac_72_errors_and_skill_with_intervals_for_both_modes(result):
    s = result["scores"]
    for mode in ("conditional", "forecast"):
        for key in ("mae", "rmse", "skill_vs_persistence", "skill_vs_climatology"):
            est, lo, hi = s[mode][key]
            assert lo <= hi and np.isfinite(est)
    est, lo, hi = s["conditional"]["mae"]
    assert lo <= est <= hi


def test_ac_73_coverage_is_reported(result):
    for mode in ("conditional", "forecast"):
        assert 0.0 <= result["scores"][mode]["coverage_80"] <= 1.0


def test_ac_74_class_f1_and_confusion_against_persistence(result):
    c = result["scores"]["classes"]
    assert c["labels"] == ["Normal", "Moderate", "High", "Severe"]
    for name in ("conditional", "forecast", "persistence"):
        assert 0.0 <= c[name]["macro_f1"] <= 1.0
        assert sum(map(sum, c[name]["confusion"])) == c["rows"]


def test_ac_75_leave_regions_out(table, years):
    dev = table[~table.water_year.isin(years["test"])]
    # the synthetic ids are all Telangana, so the state groups give one held-out state
    rows = ev.leave_regions_out(dev, district.PARAMS, years)
    names = [r["held_out"] for r in rows]
    assert "Telangana" not in names  # holding out every district leaves nothing to train on
    assert {"North-west block", "South-east block"} <= set(names)
    for r in rows:
        assert r["rows"] > 0 and np.isfinite(r["mae_model"])
    with pytest.raises(ev.TestYearsInTuning):
        ev.leave_regions_out(table, district.PARAMS, years)


def test_region_groups_cover_states_and_four_blocks():
    t = pd.DataFrame(
        {
            "district_id": ["AP-a", "AP-b", "TG-c", "TG-d"],
            "lat": [15.0, 15.0, 18.0, 18.0],
            "lon": [78.0, 80.0, 78.0, 80.0],
        }
    )
    g = ev.region_groups(t)
    assert g["Andhra Pradesh"] == ["AP-a", "AP-b"] and g["Telangana"] == ["TG-c", "TG-d"]
    assert g["North-west block"] == ["TG-c"] and g["South-east block"] == ["AP-b"]


def test_ac_76_hypothesis_rules():
    def scores(skill, diff):
        return {
            "conditional": {"skill_vs_persistence": skill},
            "forecast": {"climatology_minus_model_mae": diff},
        }

    h = ev.hypotheses(scores([0.25, 0.12, 0.35], [0.1, -0.05, 0.2]))
    assert h["H1"]["supported"] and h["H1"]["conclusive"]
    assert h["H2"]["supported"] and not h["H2"]["conclusive"]
    h = ev.hypotheses(scores([0.08, -0.02, 0.2], [-0.1, -0.3, 0.05]))
    assert not h["H1"]["supported"] and not h["H2"]["supported"]
    assert "0.10" in h["H1"]["rule"]


def test_ac_70_cli_refuses_a_second_test_run_and_needs_a_frozen_config(tmp_path, table):
    from hydrosense import cli

    table.to_parquet(tmp_path / "features.parquet")
    args = ["--processed", str(tmp_path), "--reports", str(tmp_path / "r")]
    args += ["--artefacts", str(tmp_path / "a")]
    with pytest.raises(SystemExit, match="Freeze"):
        cli.main(["evaluate", "test", *args])
    (tmp_path / "r").mkdir()
    (tmp_path / "r" / "test_results.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="used once"):
        cli.main(["evaluate", "test", *args])
    with pytest.raises(SystemExit, match="cannot change"):
        cli.main(["evaluate", "tune", *args])
