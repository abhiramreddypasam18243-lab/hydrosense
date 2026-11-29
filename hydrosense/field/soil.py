"""Soil water limits for a field (spec 7.2 step 4, AC-30).

The pipeline samples SoilGrids (1 km, five layers to 1 m) onto a 0.05° grid; this module finds
the nearest grid point with data. SoilGrids leaves built-up areas empty, so a town point uses the
nearest rural cell within about 20 km; beyond that, the FAO-56 Table 19 values for Loam. A user's
texture choice replaces SoilGrids.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm")
BOUNDS_CM = (0, 5, 15, 30, 60, 100)
SEARCH_CELLS = 4  # 0.05° cells, about 20 km
DEFAULT_TEXTURE = "Loam"
TEXTURES_CSV = Path(__file__).resolve().parents[2] / "config" / "soil_textures.csv"


@dataclass(frozen=True)
class Soil:
    theta_fc: float
    theta_wp: float
    source: str
    texture: str | None = None  # USDA texture class (topsoil), when known


def _texture(row: pd.Series) -> str | None:
    from hydrosense.domain.crops import usda_texture

    vals = [row.get(k) for k in ("sand", "silt", "clay")]
    if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals):
        return None
    total = sum(vals)
    return usda_texture(*(100 * v / total for v in vals)) if total > 0 else None


def textures(path: Path = TEXTURES_CSV) -> dict[str, tuple[float, float, str]]:
    with open(path, encoding="utf-8") as fh:
        return {
            r["texture"]: (float(r["theta_fc"]), float(r["theta_wp"]), r["source"])
            for r in csv.DictReader(fh)
        }


def layer_weights(zr_m: float) -> list[float]:
    """Thickness weights of the five layers within the root zone (the last layer is extended
    for roots deeper than 1 m)."""
    depth = zr_m * 100
    tops, bottoms = BOUNDS_CM[:-1], list(BOUNDS_CM[1:])
    bottoms[-1] = max(bottoms[-1], depth)
    w = [max(0.0, min(b, depth) - t) for t, b in zip(tops, bottoms, strict=True)]
    total = sum(w)
    return [x / total for x in w]


def _weighted(row: pd.Series, prefix: str, weights: list[float]) -> float:
    vals = np.array([row[f"{prefix}_{d}"] for d in DEPTHS], dtype=float)
    keep = ~np.isnan(vals) & (np.array(weights) > 0)
    if not keep.any():
        return math.nan
    w = np.array(weights)[keep]
    return float((vals[keep] * w).sum() / w.sum())


def lookup(
    grid: pd.DataFrame, lat: float, lon: float, zr_m: float, override: str | None = None
) -> Soil:
    table = textures()
    if override:
        fc, wp, src = table[override]
        return Soil(fc, wp, f"{override} (your choice; {src})", override)
    weights = layer_weights(zr_m)
    step = 0.05
    near = grid[
        (grid.lat.sub(lat).abs() <= SEARCH_CELLS * step + 1e-9)
        & (grid.lon.sub(lon).abs() <= SEARCH_CELLS * step + 1e-9)
    ].copy()
    if not near.empty:
        near["dist"] = np.hypot(near.lat - lat, (near.lon - lon) * math.cos(math.radians(lat)))
        for i, (_, row) in enumerate(near.sort_values("dist").iterrows()):
            fc, wp = _weighted(row, "fc", weights), _weighted(row, "wp", weights)
            if not (math.isnan(fc) or math.isnan(wp)) and fc > wp:
                km = row["dist"] * 111
                where = "at this point" if i == 0 and km < 4 else f"nearest rural cell, {km:.0f} km"
                return Soil(fc, wp, f"SoilGrids 2.0, 1 km ({where})", _texture(row))
    fc, wp, src = table[DEFAULT_TEXTURE]
    return Soil(fc, wp, f"{src}; no SoilGrids data nearby", DEFAULT_TEXTURE)
