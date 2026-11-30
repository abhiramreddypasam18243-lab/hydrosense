"""AC-61: class colours stay distinguishable with colour-vision deficiency and text meets WCAG AA
contrast."""

import tomllib
from pathlib import Path

import pytest

from hydrosense.app import common
from hydrosense.domain import accessibility as a

ROOT = Path(__file__).resolve().parents[1]
THEME = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]


def test_contrast_ratio_known_values():
    # Black on white is (1 + 0.05) / (0 + 0.05) = 21; a colour against itself is 1.
    assert a.contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert a.contrast_ratio("#777777", "#777777") == pytest.approx(1.0)
    # #777777: c = 0.4667 -> linear ((0.4667 + 0.055) / 1.055) ** 2.4 = 0.1845; (1.05)/(0.2345)
    assert a.contrast_ratio("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)


def test_simulation_keeps_greys_grey():
    # Each Machado row sums to 1, so a neutral grey stays neutral for every deficiency.
    for d in a.MACHADO_2009:
        r, g, b = a.simulate("#808080", d)
        assert r == pytest.approx(g, abs=0.01) and g == pytest.approx(b, abs=0.01)


def test_simulation_merges_red_and_green_for_deuteranopes():
    plain = a.min_difference(["#D62728", "#2CA02C"])
    deut = a.min_difference(["#D62728", "#2CA02C"], "deuteranopia")
    assert deut < plain / 2  # the classic red/green pair collapses


TEXT_PAIRS = [
    ("body text", THEME["textColor"], THEME["backgroundColor"], a.AA_NORMAL),
    ("text on panels", THEME["textColor"], THEME["secondaryBackgroundColor"], a.AA_NORMAL),
    ("kicker and links", THEME["primaryColor"], THEME["backgroundColor"], a.AA_NORMAL),
    ("note box", "#0F2A37", "#E6F0F3", a.AA_NORMAL),
    ("button text", "#FFFFFF", THEME["primaryColor"], a.AA_NORMAL),
]


@pytest.mark.parametrize("name,fg,bg,need", TEXT_PAIRS)
def test_ac_61_text_meets_wcag_aa(name, fg, bg, need):
    assert a.contrast_ratio(fg, bg) >= need, name


PALETTES = {
    "stress class": common.PSS_COLORS,
    "critical and over-exploited share": common.SHARE_COLORS,
    "trend": common.TREND_COLORS,
    "IMD rainfall": {**common.IMD_COLORS, "Insufficient data": common.PALETTE["insufficient"]},
}


@pytest.mark.parametrize("name", PALETTES)
@pytest.mark.parametrize("deficiency", [None, *a.MACHADO_2009])
def test_ac_61_class_colours_stay_distinct(name, deficiency):
    colors = list(PALETTES[name].values())
    assert a.min_difference(colors, deficiency) >= a.MIN_DELTA_E, (name, deficiency)


@pytest.mark.parametrize("name", PALETTES)
def test_ac_61_every_class_colour_has_a_label(name):
    assert all(isinstance(k, str) and k.strip() for k in PALETTES[name])
