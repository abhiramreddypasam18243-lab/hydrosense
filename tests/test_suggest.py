"""Crop suggestions for a field, the plan, rule context and computed savings (AC-41 to AC-46)."""

import datetime as dt

import pandas as pd
import pytest

from hydrosense.domain import crops as c
from hydrosense.field import suggest
from tests.test_field_soil import grid as soil_grid
from tests.test_season import GEO, climatology, observed_fetch

SUIT = {
    "Maize": c.Suitability("Maize", {"kharif", "rabi"}, 15.0, 35.0, {"medium", "heavy"}, "t"),
    "Sorghum": c.Suitability("Sorghum", {"kharif", "rabi"}, 15.0, 35.0, {"medium", "heavy"}, "t"),
    "Pearl millet": c.Suitability("Pearl millet", {"kharif"}, 15.0, 35.0, {"medium", "heavy"}, "t"),
    "Wheat": c.Suitability("Wheat", {"rabi"}, 10.0, 24.0, {"medium", "heavy"}, "t"),
    "Groundnut": c.Suitability("Groundnut", {"kharif", "rabi"}, 15.0, 35.0, {"light"}, "t"),
}


def textured_grid():
    return soil_grid().assign(sand=30.0, silt=35.0, clay=35.0)  # Clay loam -> heavy


def run(season="kharif", irrigation="flood", preds=None, calls=None, **kw):
    return suggest.suggest(
        17.05,
        78.05,
        season,
        2025,
        irrigation,
        "groundwater",
        2.0,
        geo=GEO,
        soil_grid=textured_grid(),
        climatology=climatology(rain=1.0),
        predictions=preds,
        suitability=SUIT,
        today=dt.date(2025, 7, 1),
        fetch=observed_fetch(rain=1.0, calls=calls),
        **kw,
    )


def test_ac_41_only_eligible_crops_are_suggested():
    res = run(season="kharif")
    names = [o.crop for o in res.options]
    assert "Wheat" not in names  # rabi only
    assert "Groundnut" not in names  # light soils only; this field is clay loam (heavy)
    excluded = dict(res.excluded)
    assert "season" in excluded["Wheat"] and "soils" in excluded["Groundnut"]
    assert "no suitability data" in excluded["Rice"]  # not in this fixture table
    assert res.soil_texture == "Clay loam" and res.soil_group == "heavy"


def test_ac_41_temperature_rule_uses_the_season_mean():
    # Fixture climatology: Tmax 33, Tmin 22 -> mean 27.5 °C, above wheat's 24 °C limit.
    res = run(season="rabi")
    assert "temperature" in dict(res.excluded)["Wheat"]


def test_ac_42_ranked_with_need_volume_and_reason():
    res = run()
    gross = [o.gross_mm for o in res.options]
    assert gross == sorted(gross)
    assert len(res.options) == 3 and res.message == ""
    for o in res.options:
        assert o.volume_m3 == pytest.approx(o.gross_mm * 2.0 * 10)
        assert o.reason


def test_ac_42_fewer_than_three_eligible_says_so():
    res = run(season="rabi")  # only Maize and Sorghum
    assert len(res.options) == 2 and "Only 2" in res.message


def test_weather_is_fetched_once_for_all_crops():
    calls = []
    run(calls=calls)
    assert len(calls) == 1


def test_ac_43_badge_when_district_groundwater_is_stressed():
    preds = pd.DataFrame(
        {
            "district_id": ["TG-x"],
            "scenario": ["baseline"],
            "pss_class": ["Severe"],
            "level_q50": [12.0],
        }
    )
    res = run(preds=preds)
    median = sorted(o.gross_mm for o in res.options)[1]
    assert res.badges == {o.crop for o in res.options if o.gross_mm > median}
    assert run().badges == set()


def test_ac_44_plan_takes_the_top_crop_of_each_season():
    plan = suggest.default_plan(run("kharif"), run("rabi"))
    assert plan["kharif"].crop == run("kharif").options[0].crop
    assert plan["rabi"].crop == run("rabi").options[0].crop


def test_ac_46_savings_equal_the_difference_of_two_balance_runs():
    s = suggest.method_saving(
        17.05,
        78.05,
        "Maize",
        dt.date(2025, 6, 15),
        "flood",
        "drip",
        2.0,
        geo=GEO,
        soil_grid=textured_grid(),
        climatology=climatology(rain=1.0),
        today=dt.date(2025, 7, 1),
        fetch=observed_fetch(rain=1.0),
    )
    # Same net need, different efficiency: flood 0.60, drip 0.90.
    assert s.saving_mm == pytest.approx(s.from_mm - s.to_mm)
    assert s.from_mm == pytest.approx(s.net_mm / 0.60) and s.to_mm == pytest.approx(s.net_mm / 0.90)
    assert s.saving_m3 == pytest.approx(s.saving_mm * 2.0 * 10)
