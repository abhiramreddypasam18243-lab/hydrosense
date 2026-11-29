"""Predicted seasonal stress classes (AC-19, D-11)."""

import math

import pytest

from hydrosense.domain import classes as c


@pytest.mark.parametrize(
    "percentile,label",
    [
        (0.0, "Normal"),
        (69.9, "Normal"),
        (70.0, "Moderate"),
        (84.9, "Moderate"),
        (85.0, "High"),
        (94.9, "High"),
        (95.0, "Severe"),
        (100.0, "Severe"),
    ],
)
def test_ac_19_class_boundaries(percentile, label):
    assert c.pss_class(percentile) == label


def test_percentile_is_share_of_history_at_or_above_shallowness():
    history = [float(v) for v in range(1, 11)]  # 1..10 m
    assert c.percentile_of(7.0, history) == 70.0  # 7 of 10 values are <= 7 m
    assert c.percentile_of(0.5, history) == 0.0
    assert c.percentile_of(12.0, history) == 100.0


def test_ac_19_fewer_than_10_years_is_insufficient_history():
    result = c.classify(7.0, [float(v) for v in range(1, 10)])  # 9 values
    assert result.label == "Insufficient history"
    assert math.isnan(result.percentile)


def test_classify_ignores_missing_history_values():
    history = [float(v) for v in range(1, 11)] + [float("nan")] * 3
    result = c.classify(9.5, history)
    assert result.percentile == 90.0
    assert result.label == "High"


def test_missing_prediction_is_insufficient_data():
    assert c.classify(float("nan"), [float(v) for v in range(1, 20)]).label == "Insufficient data"
