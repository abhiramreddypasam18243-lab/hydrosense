"""AC-54: insights are fixed templates filled from results."""

import math

from hydrosense.domain import insights as ins


def test_ac_54_district_insight():
    text = ins.district(
        name="Kolar",
        when="May 2026 (pre-monsoon)",
        level_q50=18.24,
        level_q10=16.91,
        level_q90=19.83,
        last_year_depth=16.1,
        main_factor="Rainfall in this season vs normal (23% below normal) → deeper by 1.4 m",
    )
    assert text == (
        "Predicted depth in Kolar for May 2026 (pre-monsoon): 18.2 m below ground "
        "(80% range 16.9–19.8 m), 2.1 m deeper than the same season last year. "
        "Main factor: rainfall in this season vs normal (23% below normal) → deeper by 1.4 m."
    )


def test_ac_54_district_insight_shallower_and_no_history():
    text = ins.district("X", "November 2025 (post-monsoon)", 5.0, 4.0, 6.0, 6.26, None)
    assert "1.3 m shallower than the same season last year." in text
    assert "Main factor" not in text
    text = ins.district("X", "November 2025 (post-monsoon)", 5.0, 4.0, 6.0, math.nan, None)
    assert text.endswith("(80% range 4.0–6.0 m).")
    same = ins.district("X", "November 2025 (post-monsoon)", 5.0, 4.0, 6.0, 5.02, None)
    assert "about the same as the same season last year" in same


def test_ac_54_insufficient_data_insight():
    assert ins.district_insufficient("Hyderabad", "May 2026 (pre-monsoon)") == (
        "Hyderabad has too few wells read recently for a May 2026 (pre-monsoon) prediction "
        "(insufficient data)."
    )


def test_ac_54_field_insight_irrigated():
    text = ins.field(
        "Maize", "Ranga Reddy", "kharif 2027", 481.4, 0.19, "flood", 120.3, 1203.0, 1.0
    )
    assert text == (
        "Maize in Ranga Reddy (kharif 2027) needs about 481 mm of water; rain and stored soil "
        "water cover 81% of it. With flood irrigation, plan for about 120 mm "
        "(1,203 m³ for 1 ha)."
    )


def test_ac_54_field_insight_rainfed():
    text = ins.field("Wheat", "Medak", "rabi 2026–27", 573.0, 0.66, "rain-fed", 0.0, None, None)
    assert text == (
        "Wheat in Medak (rabi 2026–27) needs about 573 mm of water; rain and stored soil water "
        "cover 34% of it. As a rain-fed crop it would be short of about 66% of its need."
    )


def test_ac_54_scenario_insight():
    text = ins.scenario(-20, 1.0, 0.354, "Normal", "Moderate", 63.2)
    assert text == (
        "With 20% less rain and 1.0 °C warmer, the predicted depth is 0.35 m deeper "
        "(stress class Normal → Moderate) and the field needs 63 mm more water."
    )
    text = ins.scenario(0, 0.0, 0.0, "Normal", "Normal", 0.0)
    assert text == (
        "With normal rain and normal temperature, the predicted depth is unchanged "
        "(stress class stays Normal) and the field needs the same water."
    )
    text = ins.scenario(15, 0.0, -0.21, "High", "Moderate", -40.0, district_ok=True)
    assert text.startswith("With 15% more rain and normal temperature, the predicted depth is ")
    assert "0.21 m shallower" in text and "needs 40 mm less water" in text


def test_ac_54_scenario_insight_without_district():
    text = ins.scenario(-20, 0.0, None, None, None, 30.0, district_ok=False)
    assert text == "With 20% less rain and normal temperature, the field needs 30 mm more water."


def test_ac_54_same_inputs_same_text():
    args = ("Maize", "X", "kharif 2027", 400.0, 0.3, "drip", 90.0, 900.0, 1.0)
    assert ins.field(*args) == ins.field(*args)
