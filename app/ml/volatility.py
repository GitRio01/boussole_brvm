"""Prévoir l'AMPLITUDE du mouvement à h séances (|rendement|) plutôt que son sens.

Pourquoi : le sens du rendement est presque imprévisible sur un marché peu liquide (voir compare_features), alors que
l'amplitude dépend de l'activité, des annonces et du contexte : c'est là que des actualités, des avis ou des taux
BCEAO ont une chance d'apporter quelque chose.

Référence à battre : la volatilité récente. Si les rendements journaliers ont un écart-type σ (mesuré sur 20 séances),
l'amplitude attendue à h séances vaut σ·√h·√(2/π) ; skill = 1 − RMSE(modèle) / RMSE(référence), > 0 = mieux que cela.
Même protocole anti-fuite que train.py : validation croisée temporelle avec gap = horizon.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit

from app.features.technical import ML_FEATURES
from app.ml.train import make_xgb

_K = np.sqrt(2 / np.pi)


def add_vol_target(dataset: pd.DataFrame, horizon: int, baseline: str = "hist") -> pd.DataFrame:
    """Cible = |rendement à h séances|. Deux références :

    - « gauss » : σ·√h·√(2/π), exacte si les rendements sont gaussiens. Trop pessimiste pour un titre où ~30 % des
      séances n'ont aucune variation (elle surestime l'amplitude) : battre cette référence est trop facile ;
    - « hist » (défaut) : moyenne des 60 dernières amplitudes observées à h séances (|log(c_t / c_{t-h})|, connues à t),
      référence empirique qui s'adapte au titre : c'est la plus exigeante des deux.
    """
    df = dataset.copy()
    df["target_abs"] = np.abs(np.log(df["close"].shift(-horizon) / df["close"]))
    if baseline == "gauss":
        df["vol_baseline"] = df["vol_20"] * np.sqrt(horizon) * _K
    elif baseline == "hist":
        past = np.abs(np.log(df["close"] / df["close"].shift(horizon)))
        df["vol_baseline"] = past.rolling(60, min_periods=60).mean()
    else:
        raise ValueError("baseline : 'gauss' ou 'hist'")
    return df


def evaluate_vol(dataset: pd.DataFrame, horizon: int, features: list[str] | None = None, n_splits: int = 5,
                 baseline: str = "hist") -> dict:
    features = features or ML_FEATURES
    df = add_vol_target(dataset, horizon, baseline)
    data = df.dropna(subset=ML_FEATURES + ["target_abs", "vol_baseline"]).reset_index(drop=True)
    X, y, base = data[features], data["target_abs"].to_numpy(), data["vol_baseline"].to_numpy()
    preds, idx = [], []
    for tr, te in TimeSeriesSplit(n_splits=n_splits, gap=horizon).split(X):
        model = make_xgb().fit(X.iloc[tr], y[tr])
        preds.append(model.predict(X.iloc[te]))
        idx.append(te)
    idx, pred = np.concatenate(idx), np.concatenate(preds)
    rmse = lambda p: float(np.sqrt(np.mean((y[idx] - p) ** 2)))  # noqa: E731
    r_model, r_base = rmse(pred), rmse(base[idx])
    return {"n_obs": int(len(data)), "rmse_model": r_model, "rmse_baseline": r_base, "skill": 1 - r_model / r_base}
