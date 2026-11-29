"""District scenarios on demand, clamped to the training range (spec section 8, D-08).

A tree model cannot extrapolate: beyond the driest or wettest window it saw for a district and
season, its prediction goes flat, which would look like "rain has no effect". So the scenario's
rainfall and temperature are limited to the range seen in training for that district and season,
and the result says which value was used.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pandas as pd

from hydrosense.domain.scenario import clamp
from hydrosense.models import district, forecast

RANGE_COLS = {
    "rain": "window_rain_anomaly_pct",
    "tmax": "window_tmax_anomaly_c",
    "tmin": "window_tmin_anomaly_c",
}
WINDOW_NAME = {"pre": "rabi (November–April)", "post": "monsoon (June–October)"}


def training_ranges(table: pd.DataFrame) -> pd.DataFrame:
    """Min and max of each scenario input per district and season, over the rows with a target
    (the rows the model was trained on)."""
    rows = table.dropna(subset=["target_change_m"])
    agg = {}
    for name, col in RANGE_COLS.items():
        agg[f"{name}_min"] = (col, "min")
        agg[f"{name}_max"] = (col, "max")
    agg["n_rows"] = ("target_change_m", "size")
    return rows.groupby(["district_id", "season"]).agg(**agg).reset_index()


@dataclass
class DistrictScenario:
    district_id: str
    water_year: int
    season: str
    rain_pct_asked: float
    rain_pct_used: float
    temp_asked: float
    tmax_used: float
    tmin_used: float
    prediction: dict
    top_factors: list = field(default_factory=list)
    notices: list[str] = field(default_factory=list)

    @property
    def clamped(self) -> bool:
        return bool(self.notices)


def _range(ranges: pd.DataFrame, district_id: str, season: str) -> tuple[pd.Series, bool]:
    own = ranges[(ranges.district_id == district_id) & (ranges.season == season)]
    if not own.empty:
        return own.iloc[0], True
    part = ranges[ranges.season == season]
    lows = part.filter(like="_min").min()
    highs = part.filter(like="_max").max()
    return pd.concat([lows, highs]), False


def run_district(
    model: district.QuantileModel,
    rows: pd.DataFrame,
    ranges: pd.DataFrame,
    base: pd.DataFrame,
    district_id: str,
    rain_pct: float,
    temp_c: float,
) -> DistrictScenario | None:
    """The next-season prediction for one district under the scenario, or None when the
    district has no recent reading (insufficient data)."""
    row = rows[rows.district_id == district_id]
    if row.empty:
        return None
    row = row.iloc[[0]].reset_index(drop=True)
    season = str(row["season"].iloc[0])
    lim, own = _range(ranges, district_id, season)
    rain, rain_cut = clamp(float(rain_pct), float(lim["rain_min"]), float(lim["rain_max"]))
    tmax, tmax_cut = clamp(float(temp_c), float(lim["tmax_min"]), float(lim["tmax_max"]))
    tmin, tmin_cut = clamp(float(temp_c), float(lim["tmin_min"]), float(lim["tmin_max"]))
    notices = []
    where = "this district" if own else "any district"
    window = WINDOW_NAME[season]
    if rain_cut:
        side = "drier" if rain_pct < rain else "wetter"
        notices.append(
            f"Rainfall {rain_pct:+.0f}% is {side} than any {window} season {where} had in the "
            f"training data, so the groundwater model used {rain:+.1f}%."
        )
    if tmax_cut or tmin_cut:
        notices.append(
            f"Temperature {temp_c:+.1f} °C is outside the {window} seasons {where} had in the "
            f"training data, so the groundwater model used {tmax:+.2f} °C (day) and "
            f"{tmin:+.2f} °C (night)."
        )
    scen = forecast.apply_scenario(row, rain / 100, tmax, tmin)
    pred = forecast.predict_rows(model, scen, base)[0]
    return DistrictScenario(
        district_id=district_id,
        water_year=int(row["water_year"].iloc[0]),
        season=season,
        rain_pct_asked=float(rain_pct),
        rain_pct_used=rain,
        temp_asked=float(temp_c),
        tmax_used=tmax,
        tmin_used=tmin,
        prediction=pred,
        top_factors=json.loads(pred["top_factors"]),
        notices=notices,
    )


def depth_difference(base: DistrictScenario, scen: DistrictScenario) -> float:
    """Scenario minus baseline median depth (m); positive means deeper water."""
    return float(scen.prediction["level_q50"] - base.prediction["level_q50"])


def class_change(base: DistrictScenario, scen: DistrictScenario) -> str:
    a, b = base.prediction["pss_class"], scen.prediction["pss_class"]
    return "no change" if a == b else f"{a} → {b}"
