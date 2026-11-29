"""Read the cited configuration tables (crops, crop suitability, conservation rules). File I/O
lives here, not in the pure ``domain`` package."""

from __future__ import annotations

import csv
import tomllib
from pathlib import Path

from hydrosense.domain.crops import Suitability
from hydrosense.domain.rules import Rule
from hydrosense.domain.waterbalance import Crop

CONFIG = Path(__file__).resolve().parents[2] / "config"
CROPS_CSV = CONFIG / "crops.csv"
SUITABILITY_CSV = CONFIG / "crop_suitability.csv"
RULES_TOML = CONFIG / "rules.toml"


def load_crops(path: Path = CROPS_CSV) -> list[Crop]:
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    ints = ("l_ini", "l_dev", "l_mid", "l_late")
    floats = ("kc_ini", "kc_mid", "kc_end", "zr_m", "p")
    return [
        Crop(r["crop"], *(int(r[k]) for k in ints), *(float(r[k]) for k in floats)) for r in rows
    ]


def load_suitability(path: Path = SUITABILITY_CSV) -> dict[str, Suitability]:
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out = {}
    for r in rows:
        sowing = {
            season: int(r[f"sowing_{season}_month"])
            for season in ("kharif", "rabi")
            if r.get(f"sowing_{season}_month")
        }
        out[r["crop"]] = Suitability(
            crop=r["crop"],
            seasons=set(r["seasons"].split(";")),
            t_min=float(r["t_min"]),
            t_max=float(r["t_max"]),
            soils=set(r["soils"].split(";")),
            source=f"{r['source_temperature_soil']} | {r['source_seasons']}",
            sowing_month=sowing,
            t_opt_min=float(r["t_opt_min"]),
            t_opt_max=float(r["t_opt_max"]),
        )
    return out


def load_rules(path: Path = RULES_TOML) -> list[Rule]:
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    return [
        Rule(
            id=r["id"],
            when=r["when"],
            tip=r["tip"],
            rationale=r["rationale"],
            source=r["source"],
            fires_for=r.get("fires_for", []),
            silent_for=r.get("silent_for", []),
        )
        for r in data["rule"]
    ]
