"""District boundaries: one file, standard columns, unique IDs (spec D-05, AC-03).

Every other dataset is joined to these districts, so this module decides what a
"district" is for the whole project.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

COLUMNS = [
    "district_id",
    "name",
    "state",
    "lgd_code",
    "area_km2",
    "boundary_vintage",
    "geometry",
]

# Pilot states (D-13) with the short codes used in district IDs (ISO 3166-2:IN suffixes).
PILOT_STATES = {"Andhra Pradesh": "AP", "Telangana": "TG"}

# Spellings seen in source files, mapped to the canonical state name.
_STATE_ALIASES = {
    "andhra pradesh": "Andhra Pradesh",
    "andhrapradesh": "Andhra Pradesh",
    "ap": "Andhra Pradesh",
    "telangana": "Telangana",
    "telengana": "Telangana",
    "tg": "Telangana",
    "ts": "Telangana",
}

# Equal-area projection for areas (Asia South Albers Equal Area Conic).
EQUAL_AREA_CRS = "ESRI:102028"


def slug(text: str) -> str:
    """Lower-case ASCII slug: 'Y.S.R. Kadapa' -> 'y-s-r-kadapa'."""
    spaced = re.sub(r"[^\w]+", " ", text)  # any punctuation (including dashes) separates words
    ascii_text = unicodedata.normalize("NFKD", spaced).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def polygonal(geom):
    """Keep only the area parts of a geometry (make_valid can add stray lines or points)."""
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    parts = [g for g in shapely.get_parts(geom) if g.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(parts)


def canonical_state(raw: str) -> str | None:
    return _STATE_ALIASES.get(re.sub(r"\s+", " ", str(raw)).strip().lower())


def standardise(
    raw: gpd.GeoDataFrame,
    *,
    name_col: str,
    state_col: str,
    vintage: str,
    code_col: str | None = None,
    states: dict[str, str] = PILOT_STATES,
) -> gpd.GeoDataFrame:
    """Keep the chosen states and return districts with the standard columns.

    The district ID is ``<state code>-<slug of the name>``, so the same name in two
    states (for example a "Krishna" in each) still gets two different IDs. The official
    LGD district code is kept as ``lgd_code`` when the source has one (safer than names for joins).
    """
    gdf = raw.to_crs("EPSG:4326") if raw.crs and raw.crs.to_epsg() != 4326 else raw.copy()
    gdf["state"] = gdf[state_col].map(canonical_state)
    gdf = gdf[gdf["state"].isin(states)].copy()
    gdf["name"] = gdf[name_col].astype(str).str.strip()  # keep the source's casing (NTR, SPSR)
    gdf["district_id"] = [
        f"{states[s]}-{slug(n)}" for s, n in zip(gdf["state"], gdf["name"], strict=True)
    ]

    codes = gdf[code_col] if code_col else None
    gdf["lgd_code"] = pd.array(codes if codes is not None else [None] * len(gdf), dtype="Int64")

    dupes = sorted(gdf.loc[gdf["district_id"].duplicated(keep=False), "district_id"].unique())
    if dupes:
        raise ValueError(f"duplicate district IDs: {', '.join(dupes)}")

    gdf["geometry"] = [polygonal(g) for g in shapely.make_valid(gdf.geometry.values)]
    gdf["area_km2"] = gdf.geometry.to_crs(EQUAL_AREA_CRS).area / 1e6
    gdf["boundary_vintage"] = vintage
    gdf = gdf.set_geometry("geometry").set_crs("EPSG:4326", allow_override=True)
    return gdf[COLUMNS].sort_values("district_id").reset_index(drop=True)


def simplify_for_app(gdf: gpd.GeoDataFrame, tolerance_deg: float) -> gpd.GeoDataFrame:
    """Simplify all districts together so shared borders stay shared (no gaps or overlaps)."""
    out = gdf.copy()
    out["geometry"] = shapely.coverage_simplify(gdf.geometry.values, tolerance_deg)
    return out


def hatch_lines(gdf: gpd.GeoDataFrame, spacing_deg: float = 0.06, precision: int = 3) -> dict:
    """Diagonal hatch segments clipped to each district, for the "insufficient data" pattern on
    the map (Plotly choropleths have no fill patterns). {district_id: [[[lon, lat], ...], ...]}"""
    out = {}
    for did, geom in zip(gdf["district_id"], gdf.geometry, strict=True):
        x0, y0, x1, y1 = geom.bounds
        span = (x1 - x0) + (y1 - y0)
        lines = [
            shapely.LineString([(x0 + k, y0), (x0 + k - span, y0 + span)])
            for k in np.arange(spacing_deg, 2 * span, spacing_deg)
        ]
        segments = []
        for piece in shapely.intersection(lines, geom):
            for part in getattr(piece, "geoms", [piece]):
                if isinstance(part, shapely.LineString) and part.length > spacing_deg / 100:
                    segments.append(
                        [[round(x, precision), round(y, precision)] for x, y in part.coords]
                    )
        out[did] = segments
    return out


def write_app_geojson(gdf: gpd.GeoDataFrame, path: Path, precision: int = 4) -> Path:
    """Write the small GeoJSON the app loads (coordinates rounded to ~10 m)."""
    out = gdf.copy()
    out["geometry"] = shapely.set_precision(out.geometry.values, 10.0**-precision)
    out["area_km2"] = out["area_km2"].round(1)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_file(path, driver="GeoJSON", COORDINATE_PRECISION=precision)
    return path
