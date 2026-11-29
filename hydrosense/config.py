"""Where data lives. Raw and processed data can sit outside the repository (for example outside a
OneDrive folder) by setting HYDROSENSE_DATA; the manifest always stays in the repository."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "manifest.json"


def data_root() -> Path:
    return Path(os.environ.get("HYDROSENSE_DATA", ROOT / "data"))


def raw_dir() -> Path:
    return data_root() / "raw"


def processed_dir() -> Path:
    return data_root() / "processed"
