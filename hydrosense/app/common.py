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
    "Normal": "#B8C4CC",
    "Excess": "#5AB4AC",
    "Large excess": "#01665E",
}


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
