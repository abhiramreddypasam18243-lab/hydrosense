"""FAO-56 reference evapotranspiration (AC-26, AC-27). Expected values are FAO-56's own worked
examples (Allen et al. 1998, chapters 3-4), read from the FAO web edition on 2026-11-29."""

import math

import pytest

from hydrosense.domain import fao56 as f

# Example 18: Uccle (Brussels), 6 July, 50°48'N, 100 m; Tmax 21.5, Tmin 12.3 °C; RHmax 84,
# RHmin 63 %; wind 10 km/h at 10 m; sunshine 9.25 h.
LAT, Z, DOY = 50.80, 100.0, 187
TMAX, TMIN = 21.5, 12.3


def test_example_18_parameters():
    assert f.pressure(Z) == pytest.approx(100.1, abs=0.05)
    assert f.psychrometric(f.pressure(Z)) == pytest.approx(0.0666, abs=0.0002)
    assert f.slope_svp((TMAX + TMIN) / 2) == pytest.approx(0.122, abs=0.001)
    assert f.wind_2m(10 / 3.6, 10.0) == pytest.approx(2.078, abs=0.005)


def test_example_18_vapour_pressure():
    assert f.svp(TMAX) == pytest.approx(2.564, abs=0.002)
    assert f.svp(TMIN) == pytest.approx(1.431, abs=0.002)
    assert f.es(TMAX, TMIN) == pytest.approx(1.997, abs=0.002)
    assert f.ea_from_rh_minmax(TMAX, TMIN, 84, 63) == pytest.approx(1.409, abs=0.002)


def test_example_18_radiation():
    ra = f.extraterrestrial_radiation(LAT, DOY)
    assert ra == pytest.approx(41.09, abs=0.05)
    rs = f.rs_from_sunshine(9.25, f.daylight_hours(LAT, DOY), ra)
    assert rs == pytest.approx(22.07, abs=0.1)
    ea = f.ea_from_rh_minmax(TMAX, TMIN, 84, 63)
    rnl = f.net_longwave(TMAX, TMIN, ea, rs, f.clear_sky_radiation(Z, ra))
    assert rnl == pytest.approx(3.71, abs=0.05)
    assert f.net_radiation(rs, rnl) == pytest.approx(13.28, abs=0.1)


def test_ac_26_et0_matches_fao56_example_18():
    ea = f.ea_from_rh_minmax(TMAX, TMIN, 84, 63)
    ra = f.extraterrestrial_radiation(LAT, DOY)
    rs = f.rs_from_sunshine(9.25, f.daylight_hours(LAT, DOY), ra)
    et0 = f.et0_penman_monteith(TMAX, TMIN, rs, f.wind_2m(10 / 3.6, 10.0), ea, LAT, DOY, Z)
    assert et0 == pytest.approx(3.9, abs=0.1)


def test_example_8_extraterrestrial_radiation_southern_hemisphere():
    # 3 September at 20°S: Ra = 32.2 MJ m-2 day-1, N = 11.7 h.
    assert f.extraterrestrial_radiation(-20.0, 246) == pytest.approx(32.2, abs=0.1)
    assert f.daylight_hours(-20.0, 246) == pytest.approx(11.7, abs=0.1)


def test_hargreaves_formula():
    # ET0 = 0.0023 (Tmean + 17.8) sqrt(Tmax - Tmin) 0.408 Ra, with Ra from Example 18.
    ra = f.extraterrestrial_radiation(LAT, DOY)
    expected = 0.0023 * (16.9 + 17.8) * math.sqrt(21.5 - 12.3) * 0.408 * ra
    assert f.et0_hargreaves(TMAX, TMIN, ra) == pytest.approx(expected)


def test_ac_27_hargreaves_only_when_a_penman_monteith_input_is_missing():
    day = {"tmax": 32.0, "tmin": 22.0, "rh_mean": 60.0, "u2": 2.0, "rs": 20.0}
    value, method = f.et0_daily(day, lat=17.4, doy=200, z=500.0)
    assert method == "Penman-Monteith" and value > 0
    for missing in ("rh_mean", "u2", "rs"):
        partial = {**day, missing: float("nan")}
        value, method = f.et0_daily(partial, lat=17.4, doy=200, z=500.0)
        assert method == "Hargreaves" and value > 0
    value, method = f.et0_daily({**day, "tmax": float("nan")}, lat=17.4, doy=200, z=500.0)
    assert method == "none" and math.isnan(value)


def test_ea_from_mean_humidity():
    # FAO-56 eq. 19: ea = RHmean/100 * (e°(Tmax) + e°(Tmin)) / 2
    assert f.ea_from_rh_mean(TMAX, TMIN, 73.5) == pytest.approx(0.735 * 1.997, abs=0.002)
