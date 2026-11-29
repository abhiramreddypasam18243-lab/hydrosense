"""FAO-56 crop coefficient curve and daily root-zone water balance (AC-28, AC-29, AC-31 to AC-34,
AC-36)."""

import numpy as np
import pandas as pd
import pytest

from hydrosense.domain import waterbalance as wb
from hydrosense.field import catalogue

FIXTURE = wb.Crop("Fixture", 20, 30, 40, 10, 0.3, 1.2, 0.5, 1.0, 0.5)


@pytest.mark.parametrize(
    "day,kc",
    [(0, 0.3), (20, 0.3), (35, 0.75), (50, 1.2), (90, 1.2), (95, 0.85), (100, 0.5)],
)
def test_ac_28_kc_curve_at_stage_boundaries(day, kc):
    # Development: 0.3 + (35-20)/30 * (1.2-0.3) = 0.75; late: 1.2 + (95-90)/10 * (0.5-1.2) = 0.85.
    assert wb.kc_on_day(FIXTURE, day) == pytest.approx(kc)


def test_ac_29_crop_catalogue_is_complete_and_cited():
    crops = catalogue.load_crops()
    assert len(crops) >= 10
    df = pd.read_csv(catalogue.CROPS_CSV)
    for col in ("source_stages", "source_kc", "source_root"):
        assert df[col].str.startswith("FAO-56 Table").all(), col
    for c in crops:
        assert min(c.l_ini, c.l_dev, c.l_mid, c.l_late) > 0
        assert 0 < c.kc_ini <= 1.3 and 0 < c.kc_mid <= 1.3 and 0 < c.kc_end <= 1.3
        assert 0.3 <= c.zr_m <= 2.0 and 0 < c.p < 1


def test_taw_and_adjusted_p():
    assert wb.taw(0.30, 0.15, 1.0) == pytest.approx(150.0)  # 1000 * 0.15 * 1.0 m
    assert wb.adjusted_p(0.5, 3.0) == pytest.approx(0.58)  # 0.5 + 0.04 * (5 - 3)
    assert wb.adjusted_p(0.2, 20.0) == pytest.approx(0.1)  # limited to 0.1-0.8
    assert wb.adjusted_p(0.7, 0.0) == pytest.approx(0.8)


@pytest.mark.parametrize("dr,ks", [(40, 1.0), (50, 1.0), (75, 0.5), (100, 0.0)])
def test_ac_32_stress_coefficient(dr, ks):
    # TAW 100 mm, p 0.5: RAW 50 mm; above it Ks = (TAW - Dr) / ((1 - p) TAW).
    assert wb.ks(dr, 100.0, 0.5) == pytest.approx(ks)


@pytest.mark.parametrize("irrigate", [False, True])
def test_ac_31_depletion_bounded_and_balance_closes(irrigate):
    rng = np.random.default_rng(31)
    for _ in range(40):
        n = int(rng.integers(60, 160))
        et0 = rng.uniform(2, 8, n)
        rain = np.where(rng.random(n) < 0.25, rng.gamma(1.5, 12, n), 0.0)
        kc = np.array([wb.kc_on_day(FIXTURE, d) for d in range(n)])
        b = wb.run_balance(
            et0, rain, kc, taw_mm=float(rng.uniform(40, 200)), p_table=0.5, irrigate=irrigate
        )
        assert (b.dr >= -1e-9).all() and (b.dr <= b.taw_mm + 1e-9).all()
        storage_change = b.dr_start - b.dr[-1]  # storage = TAW - Dr
        inflow = b.rain.sum() + b.irrigation.sum()
        assert inflow - b.eta.sum() - b.deep_percolation.sum() == pytest.approx(
            storage_change, abs=0.1
        )


def test_ac_33_deficit_ratio():
    n = 100
    kc = np.ones(n)
    wet = wb.run_balance(np.full(n, 5.0), np.full(n, 10.0), kc, taw_mm=100.0, p_table=0.5)
    assert wet.deficit_ratio == 0.0  # rain meets ETc every day
    previous = -1.0
    rng = np.random.default_rng(33)
    rain = np.where(rng.random(n) < 0.3, rng.gamma(2, 8, n), 0.0)
    for scale in (1.5, 1.0, 0.6, 0.3, 0.0):  # less and less rain
        r = wb.run_balance(np.full(n, 5.0), rain * scale, kc, 100.0, 0.5).deficit_ratio
        assert 0.0 <= r <= 1.0
        assert r >= previous - 1e-12
        previous = r


def test_irrigated_run_has_no_stress():
    n = 80
    b = wb.run_balance(np.full(n, 6.0), np.zeros(n), np.ones(n), 80.0, 0.5, irrigate=True)
    assert np.allclose(b.eta, b.etc)
    # No rain: the crop's water comes from irrigation plus the soil water it uses up, so
    # irrigation = sum(ETc) - depletion left at harvest. ETc = 6 mm/day, so
    # p = 0.5 + 0.04 (5 - 6) = 0.46 and RAW = 0.46 x 80 = 36.8 mm; the top-up policy ends the
    # season exactly at RAW: 480 - 36.8 = 443.2 mm.
    assert b.irrigation.sum() == pytest.approx(b.etc.sum() - b.dr[-1], abs=0.1)
    assert b.irrigation.sum() == pytest.approx(443.2, abs=0.01)
    assert b.dr[-1] <= 0.5 * 80.0 + 1e-9  # never left beyond RAW


def test_irrigation_need_never_rises_with_more_rain():
    """Top-up to RAW (D-27): more rain on any day can only lower the depletion that day and
    after, so the seasonal net irrigation is non-increasing in rain."""
    rng = np.random.default_rng(3)
    n = 120
    et0 = rng.uniform(3, 7, n)
    kc = np.linspace(0.4, 1.15, n)
    rain = rng.gamma(0.4, 8.0, n)
    previous = -1.0
    for scale in np.arange(1.4, 0.55, -0.05):  # less and less rain
        need = wb.run_balance(et0, rain * scale, kc, 120.0, 0.55, irrigate=True).irrigation.sum()
        assert need >= previous - 1e-9
        previous = need


def test_ac_34_gross_need_and_volume():
    assert wb.gross_need(120.0, 0.60) == pytest.approx(200.0)
    assert wb.gross_need(90.0, 0.90) == pytest.approx(100.0)
    assert wb.volume_m3(1.0, 1.0) == pytest.approx(10.0)  # 1 mm over 1 ha = 10 m3
    assert wb.volume_m3(250.0, 2.5) == pytest.approx(6250.0)


@pytest.mark.parametrize(
    "r,irrigation,source,pss,expected",
    [
        (0.10, "rain-fed", None, None, "Low"),
        (0.30, "rain-fed", None, None, "Moderate"),
        (0.60, "rain-fed", None, None, "High"),
        (0.80, "rain-fed", None, None, "Severe"),
        (0.20, "drip", "groundwater", "Severe", "Low"),
        (0.40, "flood", "groundwater", "Normal", "Low"),
        (0.40, "flood", "groundwater", "Moderate", "Moderate"),
        (0.40, "sprinkler", "groundwater", "High", "High"),
        (0.40, "drip", "groundwater", "Severe", "Severe"),
        (0.40, "flood", "groundwater", "Insufficient data", "Unknown"),
        (0.40, "flood", "surface water", None, "Moderate"),
    ],
)
def test_ac_36_field_stress_class_table(r, irrigation, source, pss, expected):
    assert wb.field_stress_class(r, irrigation, source, pss) == expected
