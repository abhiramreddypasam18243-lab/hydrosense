"""District groundwater model (spec section 7.1, D-06, D-08, D-21).

One model per target season (May and November), so each has its own baseline: rainfall in a
typical May is compared with other Mays, not with the monsoon. LightGBM does not allow
monotonic constraints with its quantile objective, so:
- the central estimate is a LightGBM model (squared error) with a monotonic constraint on the
  window rainfall: more rain can never predict a deeper water table;
- the 10%, 50% and 90% quantiles add the empirical quantiles of that model's out-of-fold errors
  (folds of whole water years). Each quantile is the central estimate plus a fixed offset, so
  all three stay monotonic in rainfall and can never cross.

Key factors use LightGBM's built-in TreeSHAP (``pred_contrib``), the same algorithm as SHAP's
TreeExplainer. The median's offset is part of the base value, so contributions plus base value
equal the median prediction exactly.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from hydrosense.pipeline.features import FEATURES

SEASONS = ("pre", "post")
MODEL_FEATURES = [f for f in FEATURES if f != "season_is_post"]  # constant within a season
QUANTILES = (0.1, 0.5, 0.9)
MONOTONE = {
    "window_rain_mm": -1,  # D-08: more rain, never deeper
    "window_rain_anomaly_pct": -1,
    "window_tmax_anomaly_c": 1,  # D-29: warmer, never shallower
    "window_tmin_anomaly_c": 1,
}
N_FOLDS = 5
PARAMS = {  # fixed defaults; tuned on validation years only in step 10
    "objective": "regression",
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_data_in_leaf": 20,
    "feature_fraction": 0.9,
    "lambda_l2": 1.0,
    "num_boost_round": 300,
    "seed": 42,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 1,
    "verbose": -1,
}

LABELS = {
    "last_depth_m": "Depth at the last reading",
    "depth_same_season_last_year_m": "Depth in the same season last year",
    "change_last_year_m": "Change in the same season last year",
    "offseason_depth_m": "Depth at the off-season reading",
    "prev_window_rain_anomaly_pct": "Rainfall in the previous season",
    "longterm_mean_depth_m": "Long-term average depth",
    "lat": "Location (latitude)",
    "lon": "Location (longitude)",
    "season_is_post": "Season",
    "window_rain_mm": "Rainfall in this season",
    "window_rain_anomaly_pct": "Rainfall in this season vs normal",
    "window_tmax_anomaly_c": "Daytime temperature vs normal",
    "window_tmin_anomaly_c": "Night-time temperature vs normal",
}


@dataclass
class QuantileModel:
    boosters: dict[str, lgb.Booster]  # season -> central model
    residual_quantiles: dict[str, dict[str, float]]  # season -> {"0.1": r, "0.5": r, "0.9": r}
    features: list[str] = field(default_factory=lambda: list(MODEL_FEATURES))
    params: dict = field(default_factory=lambda: dict(PARAMS))

    def model_strings(self) -> list[str]:
        strings = [self.boosters[s].model_to_string() for s in SEASONS if s in self.boosters]
        return [*strings, json.dumps(self.residual_quantiles, sort_keys=True)]


def _fit(X: pd.DataFrame, y: pd.Series, params: dict, features: list[str]) -> lgb.Booster:
    p = dict(params)
    rounds = p.pop("num_boost_round")
    p["monotone_constraints"] = [MONOTONE.get(f, 0) for f in features]
    return lgb.train(p, lgb.Dataset(X, y, free_raw_data=False), num_boost_round=rounds)


def year_folds(years: pd.Series, n_folds: int = N_FOLDS) -> np.ndarray:
    """Fold number per row: contiguous blocks of whole water years."""
    unique = np.sort(years.unique())
    blocks = np.array_split(unique, min(n_folds, len(unique)))
    fold_of = {y: i for i, block in enumerate(blocks) for y in block}
    return years.map(fold_of).to_numpy()


def train(
    table: pd.DataFrame, features: list[str] = MODEL_FEATURES, params: dict | None = None
) -> QuantileModel:
    params = dict(PARAMS if params is None else params)
    data = table.dropna(subset=["target_change_m"]).reset_index(drop=True)
    boosters, residual_quantiles = {}, {}
    for season in SEASONS:
        part = data[data["season"] == season].reset_index(drop=True)
        if part.empty:
            continue
        X = part[features].astype(float)
        y = part["target_change_m"].astype(float)
        folds = year_folds(part["water_year"])
        oof = np.full(len(part), np.nan)
        for k in np.unique(folds):
            held = folds == k
            if held.all():
                continue
            oof[held] = _fit(X[~held], y[~held], params, features).predict(X[held])
        resid = (y.to_numpy() - oof)[~np.isnan(oof)]
        residual_quantiles[season] = {str(q): float(np.quantile(resid, q)) for q in QUANTILES}
        boosters[season] = _fit(X, y, params, features)
    return QuantileModel(boosters, residual_quantiles, list(features), params)


def _season(X: pd.DataFrame) -> np.ndarray:
    return np.where(X["season_is_post"].to_numpy() == 1, "post", "pre")


def predict(model: QuantileModel, X: pd.DataFrame) -> pd.DataFrame:
    """Quantiles of the change and of the level (last depth + change)."""
    season = _season(X)
    data = X[model.features].astype(float)
    center = np.full(len(X), np.nan)
    offsets = {q: np.full(len(X), np.nan) for q in QUANTILES}
    for s in np.unique(season):
        rows = season == s
        center[rows] = model.boosters[s].predict(data[rows])
        for q in QUANTILES:
            offsets[q][rows] = model.residual_quantiles[s][str(q)]
    out = pd.DataFrame({f"q{int(q * 100)}": center + offsets[q] for q in QUANTILES}, index=X.index)
    last = X["last_depth_m"].to_numpy(dtype=float)
    for name in ("q10", "q50", "q90"):
        out[f"level_{name}"] = last + out[name]
    return out


def contributions(model: QuantileModel, X: pd.DataFrame) -> pd.DataFrame:
    """TreeSHAP contributions to the median change. The base value (the season's average
    prediction) includes the median offset, so the row sums equal the median prediction."""
    season = _season(X)
    data = X[model.features].astype(float)
    raw = np.zeros((len(X), len(model.features) + 1))
    for s in np.unique(season):
        rows = season == s
        raw[rows] = model.boosters[s].predict(data[rows], pred_contrib=True)
        raw[rows, -1] += model.residual_quantiles[s]["0.5"]
    return pd.DataFrame(raw, columns=[*model.features, "bias"], index=X.index)


def _value_text(feature: str, value: float) -> str:
    if np.isnan(value):
        return "unknown"
    if feature.endswith("_pct"):
        return f"{abs(value):.0f}% {'above' if value >= 0 else 'below'} normal"
    if feature.endswith("_c"):
        return f"{value:+.1f} °C"
    if feature.endswith("_mm"):
        return f"{value:.0f} mm"
    if feature == "change_last_year_m":
        return f"{value:+.1f} m"
    if feature.endswith("_m"):
        return f"{value:.1f} m"
    return f"{value:.2f}"


def top_factors(contrib_row: pd.Series, value_row: pd.Series, k: int = 3) -> list[dict]:
    """The k features with the largest absolute contribution, in plain words."""
    effects = contrib_row.drop(["bias", "season_is_post"], errors="ignore")
    order = effects.abs().sort_values(ascending=False).index[:k]
    out = []
    for feature in order:
        effect = float(effects[feature])
        value = float(value_row[feature])
        label = LABELS.get(feature, feature)
        direction = "deeper" if effect > 0 else "shallower"
        text = f"{label} ({_value_text(feature, value)}) → {direction} by {abs(effect):.1f} m"
        out.append(
            {"feature": feature, "label": label, "value": value, "effect_m": effect, "text": text}
        )
    return out


def data_hash(table: pd.DataFrame, features: list[str] = MODEL_FEATURES) -> str:
    cols = ["district_id", "water_year", "season", *features, "target_change_m"]
    data = table[cols].sort_values(["district_id", "water_year", "season"])
    digest = pd.util.hash_pandas_object(data, index=False).values.tobytes()
    return hashlib.sha256(digest).hexdigest()


def registry_entry(model: QuantileModel, table: pd.DataFrame, metrics: dict) -> dict:
    dhash = data_hash(table, model.features)
    blob = json.dumps(
        {"params": model.params, "features": model.features, "monotone": MONOTONE, "data": dhash},
        sort_keys=True,
    ).encode()
    return {
        "version": hashlib.sha256(blob).hexdigest()[:12],
        "trained_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "data_hash": dhash,
        "rows": int(table["target_change_m"].notna().sum()),
        "features": model.features,
        "params": model.params,
        "monotone": MONOTONE,
        "residual_quantiles": model.residual_quantiles,
        "metrics": metrics,
    }


def save(model: QuantileModel, folder: Path, entry: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("model*.txt"):
        old.unlink()
    for season, booster in model.boosters.items():
        (folder / f"model_{season}.txt").write_text(booster.model_to_string(), encoding="utf-8")
    (folder / "registry.json").write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")


def load(folder: Path) -> QuantileModel:
    entry = json.loads((folder / "registry.json").read_text(encoding="utf-8"))
    boosters = {
        s: lgb.Booster(model_str=(folder / f"model_{s}.txt").read_text(encoding="utf-8"))
        for s in SEASONS
        if (folder / f"model_{s}.txt").exists()
    }
    return QuantileModel(boosters, entry["residual_quantiles"], entry["features"], entry["params"])
