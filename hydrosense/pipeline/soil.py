"""SoilGrids 2.0 soil layers for the pilot region (spec section 4, D-16).

SoilGrids' WCS fails on the server (checked 2026-11-29), but its GeoTIFFs on files.isric.org
answer HTTP range requests, so rasterio reads only the pilot window instead of the global file.
The 1 km aggregated layers are used: water content at field capacity (wv0033, -33 kPa) and at
wilting point (wv1500, -1500 kPa) exist only at 1 km and 5 km; texture is read at the same 1 km.
Units: wv in 10^-3 cm3/cm3 (divide by 1000 for a fraction); sand/silt/clay in g/kg.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds

from hydrosense.pipeline.fetch import Source

BASE = "https://files.isric.org/soilgrids/latest/data_aggregated/1000m/"
VARIABLES = ("wv0033", "wv1500", "sand", "silt", "clay")
DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm")

# Andhra Pradesh and Telangana with a margin (west, south, east, north), degrees.
PILOT_BBOX = (76.5, 12.4, 85.0, 20.2)


@dataclass(frozen=True)
class Layer:
    variable: str
    depth: str

    @property
    def url(self) -> str:
        return f"{BASE}{self.variable}/{self.variable}_{self.depth}_mean_1000.tif"

    @property
    def filename(self) -> str:
        return f"{self.variable}_{self.depth}_mean_1000_pilot.tif"


LAYERS = [Layer(v, d) for v in VARIABLES for d in DEPTHS]

SOURCE = Source(
    dataset="soilgrids-1km-pilot",
    provider="ISRIC SoilGrids 2.0 (files.isric.org, data_aggregated/1000m)",
    url=BASE,
    licence="CC BY 4.0; attribute ISRIC - World Soil Information",
    variables="wv0033, wv1500 (10^-3 cm3/cm3); sand, silt, clay (g/kg); 5 depths to 1 m",
    coverage=f"window {PILOT_BBOX} (lon/lat) read from the global 1 km GeoTIFFs",
)


def read_window(src_path: str, bbox: tuple[float, float, float, float], out: Path) -> Path:
    """Copy the part of ``src_path`` covering ``bbox`` (lon/lat) into ``out``, unchanged."""
    with rasterio.open(src_path) as src:
        bounds = transform_bounds("EPSG:4326", src.crs, *bbox, densify_pts=21)
        w = from_bounds(*bounds, transform=src.transform)
        col0, row0 = math.floor(w.col_off), math.floor(w.row_off)
        col1, row1 = math.ceil(w.col_off + w.width), math.ceil(w.row_off + w.height)
        win = Window(col0, row0, col1 - col0, row1 - row0)
        full = Window(0, 0, src.width, src.height)
        try:
            win = win.intersection(full)
        except Exception as err:  # rasterio raises WindowError when they do not overlap
            raise ValueError(f"bbox {bbox} is outside {src_path}") from err
        if win.width <= 0 or win.height <= 0:
            raise ValueError(f"bbox {bbox} is outside {src_path}")
        data = src.read(1, window=win)
        profile = src.profile.copy()
        profile.update(
            driver="GTiff",
            height=data.shape[0],
            width=data.shape[1],
            transform=src.window_transform(win),
            compress="deflate",
            tiled=False,
        )
        for key in ("blockxsize", "blockysize", "interleave"):
            profile.pop(key, None)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    with rasterio.open(part, "w", **profile) as dst:
        dst.write(data, 1)
    os.replace(part, out)
    return out


def fetch_all(raw_dir: Path, log=print) -> list[Path]:
    out_dir = raw_dir / "soilgrids"
    paths = []
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"):
        for layer in LAYERS:
            out = out_dir / layer.filename
            if not out.exists():
                read_window("/vsicurl/" + layer.url, PILOT_BBOX, out)
            log(f"soil {layer.variable} {layer.depth}: {out.stat().st_size / 1e6:.2f} MB")
            paths.append(out)
    return paths
