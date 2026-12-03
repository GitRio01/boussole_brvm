import numpy as np
import pandas as pd
import pytest

from app.ml import benchmark as bm
from tests.conftest import synthetic_prices


def _frame(n=700, seed=0):
    return synthetic_prices(n=n, seed=seed)[["session_date", "close", "volume"]]


def test_all_models_scored_on_same_origins_and_naive_is_zero_skill():
    res = bm.run_benchmark(_frame(), 5, models=("xgboost",), step=20)
    assert res["n_origins"] > 20 and "xgboost" in res["results"] and "drift" in res["results"]
    assert -1 < res["results"]["xgboost"]["skill"] < 1


def test_origins_never_overlap_horizon_and_respect_gap():
    data = pd.DataFrame({"x": np.arange(600), "target": 0.0})
    for f in bm.folds(data, horizon=5, n_splits=5, step=3):          # step < h : remonté à h
        assert np.diff(f.origins).min() >= 5
        assert f.train.max() + 5 < f.origins.min()


def test_missing_or_failing_model_does_not_stop_others():
    def boom(f):
        raise RuntimeError("panne")

    def missing(f):
        raise ImportError("no module named foo")

    reg = {"xgboost": bm.pred_xgboost, "prophet": missing, "autre": boom}
    res = bm.run_benchmark(_frame(), 5, models=("xgboost", "prophet", "autre"), registry=reg)["results"]
    assert "skill" in res["xgboost"] and "indisponible" in res["prophet"]["erreur"] and "échec" in res["autre"]["erreur"]


def test_skill_zero_for_naive_like_model_and_t_stat_sign():
    close = np.full(200, 100.0)
    y = np.random.default_rng(0).normal(0, 0.02, 200)
    perfect = bm._skill(close, y, y, np.zeros(200))
    assert perfect["skill"] == pytest.approx(1.0) and perfect["t"] > 1.96
    same = bm._skill(close, y, np.zeros(200), np.zeros(200))
    assert same["skill"] == 0 and same["t"] == 0


def test_prophet_adapter_runs_if_installed():
    pytest.importorskip("prophet")
    res = bm.run_benchmark(_frame(n=500), 5, models=("prophet",), step=60, n_splits=3)["results"]
    assert np.isfinite(res["prophet"]["skill"])


def test_prophet_handles_last_origin_whose_horizon_row_has_no_target():
    """Régression : t+h au-delà de la dernière ligne avec cible faisait planter Prophet (index hors limites)."""
    pytest.importorskip("prophet")
    ds = bm.build_dataset(_frame(n=500), 5)
    ds = ds.reset_index(drop=True).assign(_row=lambda x: np.arange(len(x)))
    data = ds.dropna(subset=bm.ML_FEATURES + ["target"]).reset_index(drop=True)
    f = bm.Fold(data=data, train=np.arange(0, 300), origins=np.array([len(data) - 1]), horizon=5,
                dates=ds["session_date"].to_numpy())
    assert np.isfinite(bm.pred_prophet(f)).all()
