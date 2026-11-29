"""Field soil: root-zone weighting, nearest valid cell, texture fallback and override (AC-30)."""

import numpy as np
import pandas as pd
import pytest

from hydrosense.field import soil as s


def test_layer_weights_follow_root_depth():
    # Layers 0-5, 5-15, 15-30, 30-60, 60-100 cm.
    assert s.layer_weights(0.30) == pytest.approx([5 / 30, 10 / 30, 15 / 30, 0, 0])
    w = s.layer_weights(1.5)  # deeper than 1 m: the last layer stands for everything below
    assert w == pytest.approx([5 / 150, 10 / 150, 15 / 150, 30 / 150, 90 / 150])
    assert sum(s.layer_weights(0.75)) == pytest.approx(1.0)


def grid():
    lats, lons = np.arange(17.0, 17.3, 0.05), np.arange(78.0, 78.3, 0.05)
    rows = []
    for la in lats:
        for lo in lons:
            rows.append(
                {
                    "lat": round(la, 2),
                    "lon": round(lo, 2),
                    **{f"fc_{d}": 0.30 for d in s.DEPTHS},
                    **{f"wp_{d}": 0.18 for d in s.DEPTHS},
                }
            )
    df = pd.DataFrame(rows)
    town = (df.lat == 17.1) & (df.lon == 78.1)
    df.loc[town, [c for c in df.columns if c[:3] in ("fc_", "wp_")]] = np.nan  # a town pixel
    return df


def test_ac_30_soilgrids_values_at_a_rural_point():
    result = s.lookup(grid(), 17.0, 78.0, zr_m=1.0)
    assert result.theta_fc == pytest.approx(0.30) and result.theta_wp == pytest.approx(0.18)
    assert result.source.startswith("SoilGrids")


def test_ac_30_town_pixel_uses_the_nearest_rural_cell():
    result = s.lookup(grid(), 17.1, 78.1, zr_m=1.0)
    assert result.theta_fc == pytest.approx(0.30)
    assert "nearest" in result.source


def test_ac_30_far_from_any_data_falls_back_to_texture_table():
    empty = grid().assign(**{c: np.nan for c in grid().columns if c[:3] in ("fc_", "wp_")})
    result = s.lookup(empty, 17.1, 78.1, zr_m=1.0)
    assert result.source.startswith("FAO-56 Table 19")
    assert result.theta_fc == pytest.approx(0.25) and result.theta_wp == pytest.approx(0.12)  # Loam


def test_ac_30_user_override_replaces_soilgrids():
    result = s.lookup(grid(), 17.0, 78.0, zr_m=1.0, override="Clay")
    assert result.theta_fc == pytest.approx(0.36) and result.theta_wp == pytest.approx(0.22)
    assert "your choice" in result.source


def test_texture_comes_from_the_same_cell():
    g = grid().assign(sand=40.0, silt=40.0, clay=20.0)  # USDA: Loam
    assert s.lookup(g, 17.0, 78.0, zr_m=1.0).texture == "Loam"
    assert s.lookup(grid(), 17.0, 78.0, zr_m=1.0).texture is None  # no texture columns
    assert s.lookup(grid(), 17.0, 78.0, zr_m=1.0, override="Clay").texture == "Clay"
