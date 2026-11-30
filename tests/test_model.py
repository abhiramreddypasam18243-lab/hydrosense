"""District model: quantiles, monotonic rainfall, determinism, registry, SHAP.

AC-15 to AC-18 and AC-21."""

import numpy as np
import pandas as pd
import pytest

from hydrosense.models import district as m


def synthetic_table(n=600, seed=1):
    rng = np.random.default_rng(seed)
    normal = rng.uniform(400, 1000, n)
    anomaly = rng.uniform(-50, 50, n)
    df = pd.DataFrame(
        {
            "district_id": [f"TG-d{i % 20}" for i in range(n)],
            "water_year": 1995 + (np.arange(n) % 25),
            "season": np.where(np.arange(n) % 2, "post", "pre"),
            "last_depth_m": rng.uniform(2, 25, n),
            "depth_same_season_last_year_m": rng.uniform(2, 25, n),
            "change_last_year_m": rng.normal(0, 2, n),
            "offseason_depth_m": rng.uniform(2, 25, n),
            "prev_window_rain_anomaly_pct": rng.uniform(-50, 50, n),
            "longterm_mean_depth_m": rng.uniform(2, 25, n),
            "lat": rng.uniform(13, 19.5, n),
            "lon": rng.uniform(77, 84, n),
            "season_is_post": (np.arange(n) % 2).astype(int),
            "window_rain_mm": normal * (1 + anomaly / 100),
            "window_rain_anomaly_pct": anomaly,
            "window_tmax_anomaly_c": rng.normal(0, 0.7, n),
            "window_tmin_anomaly_c": rng.normal(0, 0.7, n),
        }
    )
    # Truth: more rain -> shallower (negative change); post-monsoon rises, pre-monsoon falls.
    df["target_change_m"] = (
        np.where(df.season_is_post == 1, -2.0, 2.0)
        - 0.04 * df.window_rain_anomaly_pct
        + 0.1 * (df.last_depth_m - df.longterm_mean_depth_m)
        + rng.normal(0, 0.8, n)
    )
    return df


@pytest.fixture(scope="module")
def model():
    return m.train(synthetic_table())


def test_ac_15_quantiles_ordered_and_level_is_last_plus_change(model):
    X = synthetic_table(200, seed=5)
    pred = m.predict(model, X)
    assert (pred["q10"] <= pred["q50"]).all() and (pred["q50"] <= pred["q90"]).all()
    assert np.allclose(pred["level_q50"], X["last_depth_m"].to_numpy() + pred["q50"])
    assert np.allclose(pred["level_q10"], X["last_depth_m"].to_numpy() + pred["q10"])


def test_ac_16_less_rain_never_gives_shallower_water(model):
    rows = synthetic_table(200, seed=9)
    normal = rows["window_rain_mm"] / (1 + rows["window_rain_anomaly_pct"] / 100)
    previous = None
    for f in np.linspace(-0.4, 0.4, 17):  # rainfall -40% .. +40%
        scen = rows.assign(window_rain_mm=normal * (1 + f), window_rain_anomaly_pct=100 * f)
        q50 = m.predict(model, scen)["level_q50"].to_numpy()
        if previous is not None:
            assert (q50 <= previous + 1e-9).all()  # more rain: never deeper
        previous = q50


def test_warmer_season_never_gives_shallower_water(model):
    """D-29: a warmer window (more evaporation and pumping) can never predict shallower water."""
    rows = synthetic_table(200, seed=11)
    previous = None
    for t in np.linspace(-1.5, 2.5, 17):
        scen = rows.assign(window_tmax_anomaly_c=t, window_tmin_anomaly_c=t)
        q50 = m.predict(model, scen)["level_q50"].to_numpy()
        if previous is not None:
            assert (q50 >= previous - 1e-9).all()  # warmer: never shallower
        previous = q50


def test_ac_17_training_is_deterministic():
    table = synthetic_table()
    a, b = m.train(table), m.train(table)
    X = synthetic_table(100, seed=3)
    assert np.array_equal(m.predict(a, X).to_numpy(), m.predict(b, X).to_numpy())
    assert a.model_strings() == b.model_strings()


def test_ac_18_registry_entry(model, tmp_path):
    table = synthetic_table()
    entry = m.registry_entry(model, table, metrics={"val_mae_m": 1.0})
    for key in ("version", "trained_at", "data_hash", "features", "params", "metrics"):
        assert key in entry
    assert entry["features"] == m.MODEL_FEATURES
    assert entry["data_hash"] == m.registry_entry(model, table, {})["data_hash"]
    assert entry["version"] == m.registry_entry(model, table, {})["version"]
    m.save(model, tmp_path / "model", entry)
    loaded = m.load(tmp_path / "model")
    X = synthetic_table(50, seed=4)
    assert np.allclose(m.predict(loaded, X).to_numpy(), m.predict(model, X).to_numpy())


def test_version_changes_with_the_monotone_constraints(model, monkeypatch):
    table = synthetic_table()
    before = m.registry_entry(model, table, {})["version"]
    monkeypatch.setattr(m, "MONOTONE", {"window_rain_mm": -1})
    assert m.registry_entry(model, table, {})["version"] != before


def test_ac_21_contributions_add_up_and_top_three_are_labelled(model):
    X = synthetic_table(30, seed=6)
    contrib = m.contributions(model, X)
    total = contrib[m.MODEL_FEATURES].sum(axis=1) + contrib["bias"]
    assert np.allclose(total.to_numpy(), m.predict(model, X)["q50"].to_numpy(), atol=1e-6)
    factors = m.top_factors(contrib.iloc[0], X.iloc[0])
    assert len(factors) == 3
    effects = [abs(f["effect_m"]) for f in factors]
    assert effects == sorted(effects, reverse=True)
    for f in factors:
        assert f["label"] and f["text"]
        assert ("deeper" in f["text"]) == (f["effect_m"] > 0)


def test_season_is_baseline_not_a_listed_factor(model):
    X = synthetic_table(20, seed=12)
    contrib = m.contributions(model, X)
    for i in range(len(X)):
        names = [f["feature"] for f in m.top_factors(contrib.iloc[i], X.iloc[i])]
        assert "season_is_post" not in names


def test_rainfall_is_a_top_factor_when_it_drives_the_target(model):
    X = synthetic_table(1, seed=11).assign(window_rain_anomaly_pct=-45.0)
    X["window_rain_mm"] = 300.0
    names = [f["feature"] for f in m.top_factors(m.contributions(model, X).iloc[0], X.iloc[0])]
    assert any(n.startswith("window_rain") for n in names)
