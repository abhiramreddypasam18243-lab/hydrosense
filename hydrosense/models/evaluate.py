"""Evaluation (spec section 9, D-07): tuning on validation years, a frozen configuration with a
hash, one test run against persistence and climatology, district-bootstrap intervals, class F1,
leave-regions-out cross-validation and the two hypotheses.

Integrity rules built into the code:
- ``tune`` refuses a table that contains any test-year row, so tuning has no path to them;
- ``freeze`` hashes the configuration before the test run, and ``run_test`` checks that hash;
- the CLI refuses a second test run once results exist.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json

import numpy as np
import pandas as pd

from hydrosense.domain import classes
from hydrosense.domain import metrics as mt
from hydrosense.models import district, forecast

GRID = [
    {"num_leaves": nl, "min_data_in_leaf": md, "learning_rate": lr}
    for nl in (7, 15, 31)
    for md in (10, 20, 40)
    for lr in (0.03, 0.05)
]
CLASS_LABELS = ["Normal", "Moderate", "High", "Severe"]
N_BOOT = 1000
SEED = 42
H1_SKILL = 0.10  # spec 9.4, *initial*
RULES = {
    "H1": "Conditional mode: skill = 1 - MAE(model) / MAE(persistence) >= 0.10. Supported if the "
    "point estimate is >= 0.10; conclusive if the lower end of its 95% interval is >= 0.10.",
    "H2": "Forecast mode: MAE(model) < MAE(climatology). Supported if the point estimate of "
    "MAE(climatology) - MAE(model) is > 0; conclusive if the lower end of its 95% interval is > 0.",
}


class TestYearsInTuning(ValueError):
    pass


def tune(dev: pd.DataFrame, years: dict, grid: list[dict] = GRID) -> tuple[dict, list[dict]]:
    """Pick parameters by validation MAE. ``dev`` must not contain any test-year row."""
    if dev["water_year"].isin(years["test"]).any():
        raise TestYearsInTuning("tuning was given test-year rows")
    train = dev[dev.water_year.isin(years["train"])]
    val = dev[dev.water_year.isin(years["val"])].dropna(subset=["target_change_m"])
    results = []
    for g in grid:
        params = {**district.PARAMS, **g}
        model = district.train(train, params=params)
        pred = district.predict(model, val)
        results.append(
            {
                **g,
                "val_mae": mt.mae(val.target_change_m, pred.q50),
                "val_coverage": mt.coverage(val.target_change_m, pred.q10, pred.q90),
            }
        )
    best = min(results, key=lambda r: r["val_mae"])  # ties: first in grid order
    return {**district.PARAMS, **{k: best[k] for k in grid[0]}}, results


def _hash(obj: dict) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def freeze(params: dict, years: dict, dev: pd.DataFrame) -> dict:
    """The frozen configuration and its hash, recorded before the test run (AC-70)."""
    body = {
        "params": params,
        "features": district.MODEL_FEATURES,
        "monotone": district.MONOTONE,
        "quantiles": list(district.QUANTILES),
        "split": years,
        "dev_data_hash": district.data_hash(dev),
        "bootstrap": {"n": N_BOOT, "seed": SEED, "unit": "district"},
        "hypotheses": RULES,
    }
    return {
        **body,
        "hash": _hash(body),
        "frozen_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def check_frozen(frozen: dict) -> None:
    body = {k: v for k, v in frozen.items() if k not in ("hash", "frozen_at")}
    if _hash(body) != frozen["hash"]:
        raise ValueError("the frozen configuration was changed after it was frozen")


def climatology(train: pd.DataFrame, rows: pd.DataFrame) -> np.ndarray:
    """The district's mean change for that season over the training rows."""
    means = (
        train.dropna(subset=["target_change_m"])
        .groupby(["district_id", "season"])["target_change_m"]
        .mean()
    )
    return np.array(
        [
            means.get((d, s), np.nan)
            for d, s in zip(rows["district_id"], rows["season"], strict=True)
        ]
    )


def _ci(groups, fn) -> list[float]:
    lo, hi = mt.bootstrap(groups, fn, n=N_BOOT, seed=SEED)
    return [fn(np.arange(len(groups))), lo, hi]


def _classes(values, rows, base) -> list[str]:
    out = []
    for v, d, s in zip(values, rows["district_id"], rows["season"], strict=True):
        hist = base[(base.district_id == d) & (base.season == s)]["paired_change_m"].tolist()
        out.append(classes.classify(float(v), hist).label)
    return out


def score(
    rows: pd.DataFrame,
    model_pred: pd.DataFrame,
    forecast_pred: pd.DataFrame,
    pers: np.ndarray,
    clim: np.ndarray,
    base: pd.DataFrame,
) -> dict:
    """Metrics on the rows where every system has a prediction (AC-71)."""
    ok = ~(np.isnan(pers) | np.isnan(clim) | model_pred["q50"].isna().to_numpy())
    r = rows[ok].reset_index(drop=True)
    y = r["target_change_m"].to_numpy()
    cond, fcst = model_pred[ok].reset_index(drop=True), forecast_pred[ok].reset_index(drop=True)
    p, c = pers[ok], clim[ok]
    g = r["district_id"].to_numpy()

    def m(pred):
        return lambda i: mt.mae(y[i], pred[i])

    def rm(pred):
        return lambda i: mt.rmse(y[i], pred[i])

    out = {"rows": int(len(r)), "districts": int(len(set(g)))}
    for name, pred in (
        ("persistence", p),
        ("climatology", c),
        ("conditional", cond.q50.to_numpy()),
        ("forecast", fcst.q50.to_numpy()),
    ):
        out[name] = {"mae": _ci(g, m(pred)), "rmse": _ci(g, rm(pred))}
    for mode, pr in (("conditional", cond), ("forecast", fcst)):
        q50 = pr.q50.to_numpy()
        out[mode]["skill_vs_persistence"] = _ci(
            g, lambda i, q=q50: mt.skill(mt.mae(y[i], q[i]), mt.mae(y[i], p[i]))
        )
        out[mode]["skill_vs_climatology"] = _ci(
            g, lambda i, q=q50: mt.skill(mt.mae(y[i], q[i]), mt.mae(y[i], c[i]))
        )
        out[mode]["coverage_80"] = mt.coverage(y, pr.q10, pr.q90)
    out["forecast"]["climatology_minus_model_mae"] = _ci(
        g, lambda i: mt.mae(y[i], c[i]) - mt.mae(y[i], fcst.q50.to_numpy()[i])
    )

    true = _classes(y, r, base)
    has = np.array([t in CLASS_LABELS for t in true])
    cls = {"rows": int(has.sum()), "labels": CLASS_LABELS}
    for name, pred in (
        ("conditional", cond.q50.to_numpy()),
        ("forecast", fcst.q50.to_numpy()),
        ("persistence", p),
    ):
        pc = _classes(pred, r, base)
        t_ = [t for t, h in zip(true, has, strict=True) if h]
        p_ = [x for x, h in zip(pc, has, strict=True) if h]
        cls[name] = {
            "macro_f1": mt.macro_f1(t_, p_, CLASS_LABELS),
            "confusion": mt.confusion(t_, p_, CLASS_LABELS),
        }
    out["classes"] = cls
    return out


def hypotheses(scores: dict) -> dict:
    s = scores["conditional"]["skill_vs_persistence"]
    d = scores["forecast"]["climatology_minus_model_mae"]
    return {
        "H1": {
            "rule": RULES["H1"],
            "skill": s,
            "supported": bool(s[0] >= H1_SKILL),
            "conclusive": bool(s[1] >= H1_SKILL),
        },
        "H2": {
            "rule": RULES["H2"],
            "climatology_minus_model_mae": d,
            "supported": bool(d[0] > 0),
            "conclusive": bool(d[1] > 0),
        },
    }


def forecast_rows(rows: pd.DataFrame, climate_windows: pd.DataFrame) -> pd.DataFrame:
    """The same rows with normal window rainfall and temperature (forecast mode)."""
    with_normal = rows.assign(rain_normal_mm=forecast.rain_normals(rows, climate_windows))
    return forecast.apply_scenario(with_normal, 0.0)


def run_test(
    table: pd.DataFrame, climate_windows: pd.DataFrame, base: pd.DataFrame, frozen: dict
) -> dict:
    """The single test run: train on training + validation years with the frozen parameters,
    score the test years in conditional and forecast mode against the baselines."""
    check_frozen(frozen)
    years = frozen["split"]
    dev = table[table.water_year.isin(years["train"] + years["val"])]
    test = table[table.water_year.isin(years["test"])].dropna(subset=["target_change_m"])
    test = test.reset_index(drop=True)
    model = district.train(dev, params=frozen["params"])
    scores = score(
        test,
        district.predict(model, test),
        district.predict(model, forecast_rows(test, climate_windows)),
        test["change_last_year_m"].to_numpy(dtype=float),
        climatology(dev, test),
        base,
    )
    return {
        "frozen_hash": frozen["hash"],
        "tested_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "test_years": years["test"],
        "scores": scores,
        "hypotheses": hypotheses(scores),
    }


def region_groups(table: pd.DataFrame) -> dict[str, list[str]]:
    """Leave-regions-out groups (spec 9.3): the two states, then four spatial blocks of
    neighbouring districts split at the median latitude and longitude of district centres."""
    cents = table.groupby("district_id")[["lat", "lon"]].first()
    groups = {
        "Andhra Pradesh": sorted(d for d in cents.index if d.startswith("AP-")),
        "Telangana": sorted(d for d in cents.index if d.startswith("TG-")),
    }
    mlat, mlon = cents["lat"].median(), cents["lon"].median()
    for name, sel in (
        ("North-west block", (cents.lat >= mlat) & (cents.lon < mlon)),
        ("North-east block", (cents.lat >= mlat) & (cents.lon >= mlon)),
        ("South-west block", (cents.lat < mlat) & (cents.lon < mlon)),
        ("South-east block", (cents.lat < mlat) & (cents.lon >= mlon)),
    ):
        groups[name] = sorted(cents.index[sel])
    return groups


def leave_regions_out(dev: pd.DataFrame, params: dict, years: dict) -> list[dict]:
    """Train without a region, predict it (conditional mode), on non-test years only."""
    if dev["water_year"].isin(years["test"]).any():
        raise TestYearsInTuning("leave-regions-out was given test-year rows")
    out = []
    for name, members in region_groups(dev).items():
        held = dev["district_id"].isin(members)
        rows = dev[held].dropna(subset=["target_change_m", "change_last_year_m"])
        if rows.empty or (~held).sum() == 0:
            continue
        model = district.train(dev[~held], params=params)
        pred = district.predict(model, rows).q50.to_numpy()
        y = rows["target_change_m"].to_numpy()
        pers = rows["change_last_year_m"].to_numpy()
        m_mae, p_mae = mt.mae(y, pred), mt.mae(y, pers)
        out.append(
            {
                "held_out": name,
                "districts": len(members),
                "rows": int(len(rows)),
                "mae_model": m_mae,
                "mae_persistence": p_mae,
                "skill_vs_persistence": mt.skill(m_mae, p_mae),
            }
        )
    return out
