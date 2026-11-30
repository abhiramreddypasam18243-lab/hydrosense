"""Shared helpers for the Streamlit pages: paths, build id, disclaimer, styling."""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]

DISCLAIMER = (
    "Estimates for planning and learning, based on public data with known gaps. "
    "Not agronomic or official advice."
)

# Class colours (colour-blind safe, light to dark) used across the app.
PALETTE = {
    "Andhra Pradesh": "#2A9D8F",
    "Telangana": "#457B9D",
    "insufficient": "#C9D3D9",
}


# IMD rainfall categories, dry (brown) to wet (teal); colour-blind safe diverging palette.
IMD_COLORS = {
    "No rain": "#543005",
    "Large deficient": "#8C510A",
    "Deficient": "#D8B365",
    "Normal": "#EFE3B8",  # neutral cream: distinct from the grey of "insufficient data"
    "Excess": "#5AB4AC",
    "Large excess": "#01665E",
}


# Predicted seasonal stress (sequential, light to dark; colour-blind safe) and grey for no data.
PSS_COLORS = {
    "Normal": "#7FB2D9",  # blue: stays distinct from "insufficient" grey with CVD (AC-61)
    "Moderate": "#F2C14E",
    "High": "#E07A3F",
    "Severe": "#9E2A2B",
    "Insufficient data": "#D5D9DC",
}
SHARE_COLORS = {
    "None": "#E8F1F3",
    "Up to 10%": "#FDE3B5",
    "10–25%": "#F6B26B",
    "25–50%": "#E06C3C",
    "Over 50%": "#9E2A2B",
    "Insufficient data": "#C9D3D9",
}
TREND_COLORS = {
    "Rising water table": "#2A9D8F",
    "No significant trend": "#EFE3B8",
    "Falling water table": "#B5651D",
    "Insufficient history": "#C9D3D9",
}


def season_label(water_year: int, season: str) -> str:
    """'May 2026 (pre-monsoon)' for water year 2025 'pre'; November stays in its own year."""
    if season == "pre":
        return f"May {water_year + 1} (pre-monsoon)"
    return f"November {water_year} (post-monsoon)"


def artefacts_dir() -> Path:
    return Path(os.environ.get("HYDROSENSE_ARTEFACTS", ROOT / "artefacts"))


def build_id(path: Path | None = None) -> str:
    """The build id written by the deploy script, or 'dev' when running locally."""
    path = path or ROOT / "static" / "build.json"
    try:
        return str(json.loads(Path(path).read_text(encoding="utf-8"))["build"])
    except (OSError, ValueError, KeyError):
        return "dev"


@st.cache_data(show_spinner=False)
def _read_json(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_districts() -> dict | None:
    """The exported district GeoJSON, or None if the pipeline has not been run yet."""
    path = artefacts_dir() / "districts.geojson"
    if not path.exists():
        return None
    return _read_json(str(path), path.stat().st_mtime)


def load_display_districts() -> dict | None:
    """A lighter GeoJSON for drawing maps (falls back to the full one); never for lookups."""
    path = artefacts_dir() / "districts_display.geojson"
    if not path.exists():
        return load_districts()
    return _read_json(str(path), path.stat().st_mtime)


def load_json(name: str) -> dict | None:
    """An exported JSON artefact, or None if it does not exist yet."""
    path = artefacts_dir() / name
    if not path.exists():
        return None
    return _read_json(str(path), path.stat().st_mtime)


@st.cache_data(show_spinner=False)
def _read_parquet(path: str, mtime: float):
    import pandas as pd

    return pd.read_parquet(path)


def load_table(name: str):
    """An exported artefact table, or None if it does not exist yet."""
    path = artefacts_dir() / name
    if not path.exists():
        return None
    return _read_parquet(str(path), path.stat().st_mtime)


@st.cache_resource(show_spinner=False)
def _read_model(folder: str, mtime: float):
    from hydrosense.models import district

    return district.load(Path(folder))


def load_model():
    """The exported district model (for on-demand scenarios), or None if it is missing."""
    folder = artefacts_dir() / "model"
    registry = folder / "registry.json"
    if not registry.exists():
        return None
    return _read_model(str(folder), registry.stat().st_mtime)


def selected_point(selection, points, curve: int) -> tuple[float, float] | None:
    """(lat, lon) of the clicked grid point in a Plotly selection, or None."""
    for p in (selection or {}).get("points", []):
        if p.get("curve_number") == curve and p.get("point_index") is not None:
            row = points.iloc[int(p["point_index"])]
            return float(row["lat"]), float(row["lon"])
    return None


def inject_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        html, body, [class*="css"], .stMarkdown, .stCaption { font-family: 'Inter', sans-serif; }
        .block-container { padding-top: 2rem; max-width: 1200px; }
        h1, h2, h3 { letter-spacing: -0.01em; color: #0F2A37; }
        .hs-kicker { color: #0E7490; font-weight: 600; text-transform: uppercase;
                     letter-spacing: .08em; font-size: .78rem; margin-bottom: -.4rem; }
        .hs-note { background: #E6F0F3; border-left: 4px solid #0E7490; padding: .7rem 1rem;
                   border-radius: 6px; color: #0F2A37; font-size: .92rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def header(kicker: str, title: str, subtitle: str) -> None:
    st.markdown(f'<p class="hs-kicker">{kicker}</p>', unsafe_allow_html=True)
    st.title(title)
    st.caption(subtitle)


def footer() -> None:
    st.divider()
    st.caption(f"HydroSense · Build {build_id()} · {DISCLAIMER}")
