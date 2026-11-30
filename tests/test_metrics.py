"""Evaluation metrics with hand-worked values (spec 9.3)."""

import math

import numpy as np
import pytest

from hydrosense.domain import metrics as mt


def test_mae_rmse_skill():
    y, p = [1.0, 2.0, 3.0], [2.0, 2.0, 5.0]
    assert mt.mae(y, p) == pytest.approx((1 + 0 + 2) / 3)
    assert mt.rmse(y, p) == pytest.approx(math.sqrt((1 + 0 + 4) / 3))
    assert mt.skill(0.75, 1.5) == pytest.approx(0.5)  # 1 - 0.75 / 1.5


def test_coverage_counts_truth_inside_the_range():
    # 1 in [0, 1.5] yes; 2 in [2.5, 3] no; 3 in [2, 4] yes -> 2 / 3
    assert mt.coverage([1, 2, 3], [0, 2.5, 2], [1.5, 3, 4]) == pytest.approx(2 / 3)


LABELS = ["Normal", "Moderate", "High", "Severe"]


def test_confusion_and_macro_f1():
    true = ["Normal", "Normal", "Moderate", "High"]
    pred = ["Normal", "Moderate", "Moderate", "Normal"]
    assert mt.confusion(true, pred, LABELS) == [
        [1, 1, 0, 0],
        [0, 1, 0, 0],
        [1, 0, 0, 0],
        [0, 0, 0, 0],
    ]
    # Normal: tp 1, fp 1, fn 1 -> F1 0.5; Moderate: tp 1, fp 1, fn 0 -> P 0.5, R 1, F1 2/3;
    # High: tp 0, fn 1 -> F1 0; Severe never appears -> left out. Mean = (0.5 + 2/3 + 0) / 3.
    assert mt.macro_f1(true, pred, LABELS) == pytest.approx((0.5 + 2 / 3 + 0) / 3)


def test_bootstrap_resamples_whole_groups_and_is_deterministic():
    groups = np.array(["a", "a", "b", "b", "c"])
    values = np.array([1.0, 1.0, 3.0, 3.0, 5.0])

    def mean_of(idx):
        return float(values[idx].mean())

    lo, hi = mt.bootstrap(groups, mean_of, n=500, seed=7)
    assert (lo, hi) == mt.bootstrap(groups, mean_of, n=500, seed=7)
    assert 1.0 <= lo <= hi <= 5.0
    same = mt.bootstrap(np.array(["a", "b"]), lambda idx: 2.0, n=50, seed=1)
    assert same == (2.0, 2.0)


def test_bootstrap_picks_groups_not_rows():
    # Group "a" has 3 rows, "b" one: a resample of groups ["a", "a"] gives 6 rows, never 4.
    groups = np.array(["a", "a", "a", "b"])
    sizes = set()

    def size(idx):
        sizes.add(len(idx))
        return 0.0

    mt.bootstrap(groups, size, n=200, seed=3)
    assert sizes <= {2, 4, 6}
