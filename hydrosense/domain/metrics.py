"""Evaluation metrics (spec 9.3): errors, skill, interval coverage, class F1 and a bootstrap that
resamples whole districts."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np


def mae(y: Sequence[float], p: Sequence[float]) -> float:
    return float(np.mean(np.abs(np.asarray(p, float) - np.asarray(y, float))))


def rmse(y: Sequence[float], p: Sequence[float]) -> float:
    return float(np.sqrt(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2)))


def skill(mae_model: float, mae_reference: float) -> float:
    """1 - MAE(model) / MAE(reference): 0 = no better than the reference, 1 = perfect."""
    return 1.0 - mae_model / mae_reference


def coverage(y: Sequence[float], lo: Sequence[float], hi: Sequence[float]) -> float:
    y = np.asarray(y, float)
    return float(np.mean((y >= np.asarray(lo, float)) & (y <= np.asarray(hi, float))))


def confusion(true: Sequence[str], pred: Sequence[str], labels: Sequence[str]) -> list[list[int]]:
    """Rows are the true class, columns the predicted class, in the order of ``labels``."""
    pos = {k: i for i, k in enumerate(labels)}
    out = [[0] * len(labels) for _ in labels]
    for t, p in zip(true, pred, strict=True):
        out[pos[t]][pos[p]] += 1
    return out


def macro_f1(true: Sequence[str], pred: Sequence[str], labels: Sequence[str]) -> float:
    """Mean F1 over the labels that occur in ``true`` or ``pred`` (as scikit-learn does)."""
    m = np.array(confusion(true, pred, labels))
    scores = []
    for i in range(len(labels)):
        tp = m[i, i]
        fp = m[:, i].sum() - tp
        fn = m[i, :].sum() - tp
        if tp + fp + fn == 0:
            continue  # the class never appears
        scores.append(2 * tp / (2 * tp + fp + fn))
    return float(np.mean(scores))


def bootstrap(
    groups: Sequence,
    statistic: Callable[[np.ndarray], float],
    n: int = 1000,
    seed: int = 42,
    level: float = 0.95,
) -> tuple[float, float]:
    """Percentile interval of ``statistic`` over resamples of whole groups (districts): each
    resample draws as many groups as there are, with replacement, and keeps all their rows."""
    groups = np.asarray(groups)
    unique = np.unique(groups)
    rows = {g: np.flatnonzero(groups == g) for g in unique}
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n):
        pick = rng.choice(unique, size=len(unique), replace=True)
        idx = np.concatenate([rows[g] for g in pick])
        values.append(statistic(idx))
    tail = (1 - level) / 2 * 100
    lo, hi = np.percentile(values, [tail, 100 - tail])
    return float(lo), float(hi)
