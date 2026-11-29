"""FAO-56 single crop coefficient and daily root-zone water balance (chapters 6 and 8).

Pure functions apart from ``load_crops`` (which reads the cited catalogue). Depths in mm.
- Kc curve (eq. 66): constant Kc ini, linear to Kc mid over development, constant mid-season,
  linear to Kc end over the late season.
- TAW = 1000 (theta_FC - theta_WP) Zr (eq. 82); RAW = p TAW (eq. 83), with p adjusted for the
  day's ETc: p = p_table + 0.04 (5 - ETc), limited to 0.1-0.8 (Table 22 footnote).
- Ks = 1 while depletion Dr <= RAW, else (TAW - Dr) / ((1 - p) TAW) (eq. 84). ETa = Ks ETc.
- Dr(i) = Dr(i-1) - rain(i) - irrigation(i) + ETa(i) (eq. 85, runoff and capillary rise
  ignored); water above field capacity drains as deep percolation. The season starts at field
  capacity (Dr = 0).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CROPS_CSV = Path(__file__).resolve().parents[2] / "config" / "crops.csv"
EFFICIENCY = {"flood": 0.60, "sprinkler": 0.75, "drip": 0.90}  # initial (spec 7.2)


@dataclass(frozen=True)
class Crop:
    name: str
    l_ini: int
    l_dev: int
    l_mid: int
    l_late: int
    kc_ini: float
    kc_mid: float
    kc_end: float
    zr_m: float
    p: float

    @property
    def length(self) -> int:
        return self.l_ini + self.l_dev + self.l_mid + self.l_late


def load_crops(path: Path = CROPS_CSV) -> list[Crop]:
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    ints = ("l_ini", "l_dev", "l_mid", "l_late")
    floats = ("kc_ini", "kc_mid", "kc_end", "zr_m", "p")
    return [
        Crop(r["crop"], *(int(r[k]) for k in ints), *(float(r[k]) for k in floats)) for r in rows
    ]


def kc_on_day(crop: Crop, day: float) -> float:
    """Kc on a day counted from sowing (day 0 = sowing, day = length = harvest)."""
    breaks = np.cumsum([0, crop.l_ini, crop.l_dev, crop.l_mid, crop.l_late])
    values = [crop.kc_ini, crop.kc_ini, crop.kc_mid, crop.kc_mid, crop.kc_end]
    return float(np.interp(day, breaks, values))


def taw(theta_fc: float, theta_wp: float, zr_m: float) -> float:
    return 1000 * (theta_fc - theta_wp) * zr_m


def adjusted_p(p_table: float, etc: float) -> float:
    return float(min(0.8, max(0.1, p_table + 0.04 * (5 - etc))))


def ks(dr: float, taw_mm: float, p: float) -> float:
    if taw_mm <= 0:
        return 0.0
    raw = p * taw_mm
    if dr <= raw:
        return 1.0
    return float(min(1.0, max(0.0, (taw_mm - dr) / ((1 - p) * taw_mm))))


@dataclass
class Balance:
    taw_mm: float
    dr_start: float
    etc: np.ndarray
    eta: np.ndarray
    rain: np.ndarray
    irrigation: np.ndarray
    deep_percolation: np.ndarray
    dr: np.ndarray  # depletion at the end of each day

    @property
    def deficit_ratio(self) -> float:
        total = self.etc.sum()
        return float(min(1.0, max(0.0, 1 - self.eta.sum() / total))) if total > 0 else 0.0


def run_balance(
    et0: np.ndarray,
    rain: np.ndarray,
    kc: np.ndarray,
    taw_mm: float,
    p_table: float,
    irrigate: bool = False,
) -> Balance:
    """Daily root-zone balance. With ``irrigate``, the root zone is refilled to field capacity
    whenever the day would otherwise end with depletion above RAW (no stress)."""
    n = len(et0)
    etc = np.asarray(kc, float) * np.asarray(et0, float)
    rain = np.asarray(rain, float)
    eta, irr, dp, drs = (np.zeros(n) for _ in range(4))
    dr = 0.0
    for i in range(n):
        p = adjusted_p(p_table, etc[i])
        if irrigate and dr + etc[i] - rain[i] > p * taw_mm:
            irr[i] = max(0.0, dr + etc[i] - rain[i])
            k = 1.0
        else:
            k = ks(dr, taw_mm, p)
        eta[i] = k * etc[i]
        new = dr - rain[i] - irr[i] + eta[i]
        if new < 0:
            dp[i], new = -new, 0.0
        if new > taw_mm:  # cannot extract below the wilting point
            eta[i] -= new - taw_mm
            new = taw_mm
        drs[i] = dr = new
    return Balance(taw_mm, 0.0, etc, eta, rain, irr, dp, drs)


def gross_need(net_mm: float, efficiency: float) -> float:
    return net_mm / efficiency


def volume_m3(depth_mm: float, area_ha: float) -> float:
    """1 mm of water over 1 ha is 10 m3."""
    return depth_mm * area_ha * 10


RAINFED_CLASSES = ((0.75, "Severe"), (0.50, "High"), (0.25, "Moderate"))
PSS_TO_FIELD = {"Normal": "Low", "Moderate": "Moderate", "High": "High", "Severe": "Severe"}


def field_stress_class(
    r: float, irrigation: str, source: str | None, district_pss: str | None
) -> str:
    """Field stress class (spec section 7.2 table). R is the rain-fed deficit ratio."""
    if irrigation == "rain-fed":
        for threshold, label in RAINFED_CLASSES:
            if r >= threshold:
                return label
        return "Low"
    if r < 0.25:
        return "Low"
    if source == "groundwater":
        return PSS_TO_FIELD.get(district_pss or "", "Unknown")
    return "Moderate"  # surface water is not modelled in v1
