"""Crop eligibility, ranking, badges and the one-year plan (AC-41 to AC-44)."""

import pytest

from hydrosense.domain import crops as c


@pytest.mark.parametrize(
    "sand,silt,clay,texture",
    [
        (90, 5, 5, "Sand"),
        (80, 12, 8, "Loamy sand"),
        (65, 20, 15, "Sandy loam"),
        (40, 40, 20, "Loam"),
        (20, 65, 15, "Silt loam"),
        (5, 88, 7, "Silt"),
        (60, 10, 30, "Sandy clay loam"),
        (30, 35, 35, "Clay loam"),
        (10, 55, 35, "Silty clay loam"),
        (50, 10, 40, "Sandy clay"),
        (5, 50, 45, "Silty clay"),
        (20, 20, 60, "Clay"),
    ],
)
def test_usda_texture_classes(sand, silt, clay, texture):
    assert c.usda_texture(sand, silt, clay) == texture


def test_texture_groups():
    assert c.texture_group("Loamy sand") == "light"
    assert c.texture_group("Loam") == "medium"
    assert c.texture_group("Clay") == "heavy"


SUIT = {
    "Wheat": c.Suitability("Wheat", {"rabi"}, 10.0, 30.0, {"medium", "heavy"}, "test"),
    "Rice": c.Suitability("Rice", {"kharif", "rabi"}, 18.0, 36.0, {"medium", "heavy"}, "test"),
    "Groundnut": c.Suitability(
        "Groundnut", {"kharif", "rabi"}, 15.0, 35.0, {"light", "medium"}, "test"
    ),
}


def test_ac_41_out_of_season_crop_is_never_eligible():
    ok, reason = c.eligible(SUIT["Wheat"], "kharif", "medium", 25.0)
    assert not ok and "season" in reason


def test_ac_41_soil_and_temperature_rules():
    assert not c.eligible(SUIT["Groundnut"], "kharif", "heavy", 27.0)[0]
    ok, reason = c.eligible(SUIT["Rice"], "rabi", "heavy", 16.0)  # too cold
    assert not ok and "temperature" in reason
    assert c.eligible(SUIT["Rice"], "kharif", "heavy", 28.0) == (True, "")


def option(name, gross, r):
    return c.Option(
        crop=name,
        gross_mm=gross,
        net_mm=gross * 0.9,
        deficit_ratio=r,
        volume_m3=gross * 10,
        reason="",
    )


def test_ac_42_ranked_by_gross_need_then_deficit():
    ranked = c.rank([option("A", 300, 0.4), option("B", 120, 0.6), option("C", 120, 0.2)])
    assert [o.crop for o in ranked] == ["C", "B", "A"]


def test_ac_43_high_water_badge_only_when_district_is_stressed():
    opts = [
        option("A", 100, 0.2),
        option("B", 200, 0.3),
        option("C", 300, 0.4),
        option("D", 400, 0.5),
    ]
    # Median gross need of the season's options = 250 mm; C and D are above it.
    assert c.high_water_crops(opts, "High") == {"C", "D"}
    assert c.high_water_crops(opts, "Severe") == {"C", "D"}
    assert c.high_water_crops(opts, "Normal") == set()
    assert c.high_water_crops(opts, "Insufficient data") == set()


def test_ac_44_plan_totals_and_difference():
    best = {"kharif": option("Sorghum", 50, 0.1), "rabi": option("Groundnut", 250, 0.5)}
    mine = {"kharif": option("Rice", 400, 0.2), "rabi": option("Groundnut", 250, 0.5)}
    assert c.plan_total(best) == (300.0, 3000.0)
    diff = c.plan_difference(mine, best)
    assert diff == pytest.approx((350.0, 3500.0))  # my plan needs 350 mm (3,500 m3/ha) more


def test_suitability_table_is_complete_and_cited():
    from hydrosense.field import catalogue

    suit = catalogue.load_suitability()
    crops = {x.name for x in catalogue.load_crops()}
    assert set(suit) == crops  # one row per catalogue crop
    for s in suit.values():
        assert s.seasons <= {"kharif", "rabi", "annual"} and s.seasons
        assert s.soils <= {"light", "medium", "heavy"} and s.soils
        assert s.t_min < s.t_opt_min <= s.t_opt_max < s.t_max
        assert "EcoCrop" in s.source and "MIRCA2000" in s.source
        for season in s.seasons - {"annual"}:
            assert 1 <= s.sowing_month[season] <= 12


def test_whole_year_crop_is_never_a_seasonal_suggestion():
    cane = c.Suitability("Sugarcane", {"annual"}, 15.0, 41.0, {"heavy"}, "t")
    ok, reason = c.eligible(cane, "kharif", "heavy", 28.0)
    assert not ok and "whole-year" in reason
