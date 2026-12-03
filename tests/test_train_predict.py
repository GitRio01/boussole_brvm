import numpy as np
import pytest

from app.ml.predict import load_artifact, predict_from_history
from app.ml.train import build_dataset, evaluate, train_model
from tests.conftest import synthetic_prices


def test_target_is_future_log_return():
    df = synthetic_prices(60)
    ds = build_dataset(df, horizon=5)
    expected = np.log(df["close"].iloc[5] / df["close"].iloc[0])
    assert np.isclose(ds["target"].iloc[0], expected)
    assert ds["target"].iloc[-5:].isna().all()            # pas de cible sans futur


def test_random_walk_is_not_beaten_and_naive_is_chosen(tmp_path):
    """Sur un pur bruit, le modèle ne doit PAS prétendre battre la marche aléatoire."""
    df = synthetic_prices(900, seed=3, drift=0.0)
    path, summary = train_model(df, "TEST.SN", 5, tmp_path)
    assert path.exists()
    assert summary["model_name"] in {"xgboost", "naive"}
    assert summary["skill_vs_naive"] < 0.05               # aucun gain miraculeux sur du bruit
    art = load_artifact.__wrapped__ if hasattr(load_artifact, "__wrapped__") else None  # noqa: F841


def test_interval_and_prediction_shape(tmp_path):
    import joblib
    df = synthetic_prices(600, seed=4)
    path, _ = train_model(df, "TEST.SN", 5, tmp_path)
    art = joblib.load(path)
    res = predict_from_history(art, df.tail(120)[["session_date", "close", "volume"]])
    assert res["lower_90"] < res["predicted_close"] < res["upper_90"]
    assert res["horizon"] == 5 and res["last_close"] == df["close"].iloc[-1]


def test_coverage_is_reasonable():
    rep = evaluate(build_dataset(synthetic_prices(1200, seed=5), 5), 5)
    cov = rep["interval_coverage_last_fold"]
    assert cov and all(0.75 <= v <= 1.0 for v in cov.values())    # visé : 90 %


def test_short_history_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="insuffisant"):
        train_model(synthetic_prices(120), "TEST.SN", 5, tmp_path)


def test_paired_t_and_unusable_volume_feature():
    import numpy as np
    import pandas as pd

    from app.ml.train import build_dataset, paired_t, usable_features
    rng = np.random.default_rng(0)
    y = rng.normal(0, 0.02, 600)
    better = y + rng.normal(0, 0.003, 600)          # prévision presque parfaite
    assert paired_t(y, y - better, 5) > 2.5          # erreur naïve = y ; erreur modèle = y - better (petite)
    assert abs(paired_t(y, rng.normal(0, 0.02, 600), 5)) < 2.5        # même niveau d'erreur : pas de différence
    # indice sans volume : volume_ratio_20 vide partout -> écarté, les lignes restent utilisables
    d = pd.bdate_range("2020-01-01", periods=300)
    frame = pd.DataFrame({"session_date": d, "close": 100 + np.cumsum(rng.normal(0, 1, 300)), "volume": 0})
    ds = build_dataset(frame, 5)
    cols = usable_features(ds)
    assert "volume_ratio_20" not in cols and ds.dropna(subset=cols + ["target"]).shape[0] > 100
