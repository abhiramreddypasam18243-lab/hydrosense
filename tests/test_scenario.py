"""Scenarios: lever ranges, clamping, side-by-side differences, monotonic end to end, links,
determinism (AC-47 to AC-52)."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from hydrosense.domain import scenario as sc
from hydrosense.field import scenario as fs
from hydrosense.models import district as m
from hydrosense.models import forecast as fc
from hydrosense.models import scenario as ms
from tests.test_field_soil import grid as soil_grid
from tests.test_forecast import inputs
from tests.test_model import synthetic_table
from tests.test_season import GEO, climatology, observed_fetch

TODAY = dt.date(2026, 11, 29)
CROPS = {"kharif": ["Maize", "Rice"], "rabi": ["Wheat", "Rice"]}


# AC-47: lever ranges and steps (spec section 8)
def test_ac_47_lever_ranges_and_steps():
    assert sc.RAIN_PCT == (-40, 40, 5)
    assert sc.TEMP_C == (0.0, 2.0, 0.5)
    assert sc.SOWING_SHIFT_DAYS[:2] == (-30, 30)
    assert sc.IRRIGATION == ("rain-fed", "flood", "sprinkler", "drip")


def test_snap_clips_and_rounds_to_the_step():
    assert sc.snap(-47, *sc.RAIN_PCT) == -40
    assert sc.snap(12, *sc.RAIN_PCT) == 10
    assert sc.snap(13, *sc.RAIN_PCT) == 15
    assert sc.snap(0.7, *sc.TEMP_C) == 0.5
    assert sc.snap(9, *sc.TEMP_C) == 2.0


def test_clamp_reports_whether_it_limited():
    assert sc.clamp(-40, -32.5, 61.0) == (-32.5, True)
    assert sc.clamp(10, -32.5, 61.0) == (10, False)


def test_season_year_is_the_current_or_next_season():
    assert sc.season_year("kharif", dt.date(2026, 11, 29)) == 2027
    assert sc.season_year("kharif", dt.date(2026, 7, 1)) == 2026
    assert sc.season_year("rabi", dt.date(2026, 11, 29)) == 2026
    assert sc.season_year("rabi", dt.date(2027, 2, 1)) == 2026


# AC-51: the link reproduces the scenario
def test_ac_51_query_round_trip():
    state = sc.ScenarioState(
        district="TG-x",
        season="kharif",
        crop="Maize",
        irrigation="flood",
        area_ha=2.5,
        rain_pct=-25,
        temp_c=1.5,
        scenario_crop="Rice",
        scenario_irrigation="drip",
        shift_days=-10,
    )
    params = sc.to_query(state)
    assert params["rain"] == "-25" and params["temp"] == "1.5" and params["shift"] == "-10"
    back = sc.from_query(
        params,
        districts=["TG-x", "TG-y"],
        crops_by_season=CROPS,
        default_district="TG-y",
        default_season="rabi",
    )
    assert back == state


def test_ac_51_hand_edited_link_is_snapped_and_defaults_fill_gaps():
    back = sc.from_query(
        {"district": "nowhere", "rain": "-73", "temp": "abc", "crop": "Wheat", "irr": "hose"},
        districts=["TG-x"],
        crops_by_season=CROPS,
        default_district="TG-x",
        default_season="kharif",
    )
    assert back.district == "TG-x" and back.season == "kharif"
    assert back.rain_pct == -40 and back.temp_c == 0.0
    assert back.crop == "Maize"  # wheat is not a kharif crop
    assert back.irrigation == "flood"


# District side
def district_fixture():
    model = m.train(synthetic_table())
    levels, changes, clim, cents = inputs()
    rows, _ = fc.scenario_rows(levels, changes, clim, cents)
    return model, rows, fc.base_changes(changes)


@pytest.fixture(scope="module")
def district_parts():
    return district_fixture()


def ranges_for(rows, rain=(-50.0, 50.0), temp=(-1.0, 2.5)):
    return pd.DataFrame(
        {
            "district_id": rows["district_id"],
            "season": rows["season"],
            "rain_min": rain[0],
            "rain_max": rain[1],
            "tmax_min": temp[0],
            "tmax_max": temp[1],
            "tmin_min": temp[0],
            "tmin_max": temp[1],
            "n_rows": 25,
        }
    )


def test_training_ranges_cover_only_rows_with_a_target():
    table = pd.DataFrame(
        {
            "district_id": "TG-a",
            "season": "pre",
            "window_rain_anomaly_pct": [-30.0, 10.0, 90.0],
            "window_tmax_anomaly_c": [0.2, -0.4, 3.0],
            "window_tmin_anomaly_c": [0.1, 0.5, 3.0],
            "target_change_m": [1.0, 2.0, np.nan],
        }
    )
    r = ms.training_ranges(table).iloc[0]
    assert (r.rain_min, r.rain_max) == (-30.0, 10.0)
    assert (r.tmax_min, r.tmax_max, r.tmin_min, r.tmin_max) == (-0.4, 0.2, 0.1, 0.5)
    assert r.n_rows == 2


def test_ac_48_rainfall_outside_the_training_range_is_clamped(district_parts):
    model, rows, base = district_parts
    ranges = ranges_for(rows, rain=(-32.5, 61.0))
    scen = ms.run_district(model, rows, ranges, base, "TG-a", -40, 0.0)
    assert scen.rain_pct_used == -32.5 and scen.clamped
    assert "-32.5%" in scen.notices[0]
    at_edge = ms.run_district(model, rows, ranges, base, "TG-a", -32.5, 0.0)
    assert scen.prediction["level_q50"] == at_edge.prediction["level_q50"]
    assert not at_edge.clamped


def test_ac_48_temperature_outside_the_training_range_is_clamped(district_parts):
    model, rows, base = district_parts
    ranges = ranges_for(rows, temp=(-0.8, 1.2))
    scen = ms.run_district(model, rows, ranges, base, "TG-a", 0, 2.0)
    assert (scen.tmax_used, scen.tmin_used) == (1.2, 1.2)
    assert "+1.20 °C" in scen.notices[0]
    inside = ms.run_district(model, rows, ranges, base, "TG-a", 0, 1.0)
    assert inside.tmax_used == 1.0 and not inside.clamped


def test_district_without_a_recent_reading_has_no_scenario(district_parts):
    model, rows, base = district_parts
    assert ms.run_district(model, rows, ranges_for(rows), base, "AP-c", -20, 0.0) is None


# AC-49: side by side with differences in m, class, mm and m3
def test_ac_49_differences(district_parts):
    model, rows, base = district_parts
    ranges = ranges_for(rows)
    b = ms.run_district(model, rows, ranges, base, "TG-a", 0, 0.0)
    s = ms.run_district(model, rows, ranges, base, "TG-a", -40, 0.0)
    diff = ms.depth_difference(b, s)
    assert diff == pytest.approx(s.prediction["level_q50"] - b.prediction["level_q50"])
    assert diff >= 0  # less rain: deeper or equal
    if b.prediction["pss_class"] == s.prediction["pss_class"]:
        assert ms.class_change(b, s) == "no change"
    else:
        assert "→" in ms.class_change(b, s)

    pair = field_pair(sc.ScenarioState("TG-x", "kharif", "Maize", "flood", 2.0, rain_pct=-40))
    mm_b = fs.irrigation_mm(pair.baseline, pair.baseline_request)
    mm_s = fs.irrigation_mm(pair.scenario, pair.scenario_request)
    assert mm_s >= mm_b
    assert pair.scenario.volume_m3 - pair.baseline.volume_m3 == pytest.approx(
        (mm_s - mm_b) * 2.0 * 10
    )


# Field side
def field_pair(state, today=TODAY, fetch=None):
    return fs.run_pair(
        state,
        17.05,
        78.05,
        geo=GEO,
        soil_grid=soil_grid(),
        climatology=climatology(),
        baseline_pss="Normal",
        scenario_pss="Normal",
        today=today,
        fetch=fetch or observed_fetch(),
    )


def test_field_baseline_uses_normal_weather_and_scenario_uses_the_levers():
    state = sc.ScenarioState(
        "TG-x", "kharif", "Maize", "rain-fed", 1.0, rain_pct=-20, temp_c=1.0, shift_days=10
    )
    pair = field_pair(state)
    assert pair.baseline_request.rain_change == 0.0 and pair.baseline_request.temp_change == 0.0
    assert pair.scenario_request.rain_change == -0.2 and pair.scenario_request.temp_change == 1.0
    assert pair.baseline_request.sowing == dt.date(2027, 7, 15)  # MIRCA2000 maize kharif: July
    assert pair.scenario_request.sowing == dt.date(2027, 7, 25)
    assert pair.scenario.rain_mm == pytest.approx(0.8 * pair.baseline.rain_mm, rel=0.02)


def test_scenario_crop_and_method_levers_change_only_the_scenario():
    state = sc.ScenarioState(
        "TG-x", "kharif", "Maize", "flood", 1.0, scenario_crop="Rice", scenario_irrigation="drip"
    )
    pair = field_pair(state)
    assert pair.baseline.crop == "Maize" and pair.scenario.crop == "Rice"
    assert pair.baseline_request.irrigation == "flood"
    assert pair.scenario_request.irrigation == "drip"


# AC-50: -40% .. +40% end to end
def test_ac_50_more_rain_never_deepens_water_or_raises_the_field_deficit(district_parts):
    model, rows, base = district_parts
    ranges = ranges_for(rows)
    depths, deficits, needs = [], [], []
    for pct in range(-40, 45, 5):
        d = ms.run_district(model, rows, ranges, base, "TG-a", pct, 0.0)
        depths.append(d.prediction["level_q50"])
        state = sc.ScenarioState("TG-x", "kharif", "Maize", "flood", 1.0, rain_pct=pct)
        pair = field_pair(state)
        deficits.append(pair.scenario.deficit_ratio)
        needs.append(pair.scenario.gross_irrigation_mm)
    assert all(a >= b for a, b in zip(depths, depths[1:], strict=False))
    assert all(a >= b - 1e-9 for a, b in zip(deficits, deficits[1:], strict=False))
    assert all(a >= b - 1e-9 for a, b in zip(needs, needs[1:], strict=False))  # D-27
    assert depths[0] > depths[-1] and deficits[0] > deficits[-1]  # the levers do something


# AC-52: same inputs, same outputs
def test_ac_52_scenarios_are_deterministic():
    model, rows, base = district_fixture()
    model2, rows2, base2 = district_fixture()
    a = ms.run_district(model, rows, ranges_for(rows), base, "TG-b", -15, 0.5)
    b = ms.run_district(model2, rows2, ranges_for(rows2), base2, "TG-b", -15, 0.5)
    assert a.prediction == b.prediction and a.notices == b.notices
    state = sc.ScenarioState("TG-x", "kharif", "Maize", "sprinkler", 3.0, rain_pct=-15)
    p1, p2 = field_pair(state), field_pair(state)
    assert p1.scenario.gross_irrigation_mm == p2.scenario.gross_irrigation_mm
    assert p1.scenario.deficit_ratio == p2.scenario.deficit_ratio
