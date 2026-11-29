"""Predicted seasonal stress (PSS) classes (spec section 7.1, D-11). Pure functions, no I/O.

The predicted depth is placed in the district's own history for the same season: the
percentile is the share of past depths that are at or above (no deeper than) it. A deep year for
a usually shallow district counts as stress even if another district is always deeper.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MIN_HISTORY = 10
THRESHOLDS = ((95.0, "Severe"), (85.0, "High"), (70.0, "Moderate"))  # initial (spec 7.1)
ORDER = ["Normal", "Moderate", "High", "Severe"]


@dataclass(frozen=True)
class Stress:
    percentile: float
    label: str


def percentile_of(value: float, history: list[float]) -> float:
    values = [h for h in history if not math.isnan(h)]
    return 100.0 * sum(h <= value for h in values) / len(values)


def pss_class(percentile: float) -> str:
    for threshold, label in THRESHOLDS:
        if percentile >= threshold:
            return label
    return "Normal"


def classify(value: float, history: list[float], min_history: int = MIN_HISTORY) -> Stress:
    if value is None or math.isnan(value):
        return Stress(math.nan, "Insufficient data")
    values = [h for h in history if not math.isnan(h)]
    if len(values) < min_history:
        return Stress(math.nan, "Insufficient history")
    p = percentile_of(value, values)
    return Stress(p, pss_class(p))
