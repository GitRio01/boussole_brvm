"""Compare XGBoost et Prophet à la marche aléatoire, sur exactement les mêmes séances (étape 5).

Protocole commun (identique à train.evaluate) :
  - cible = log(cours[t+h] / cours[t]) : le rendement à h séances ;
  - validation « marche en avant » : 5 plis temporels, `gap = h` entre apprentissage et test ;
  - tous les modèles sont notés aux MÊMES « origines » t : une séance sur `step` du pli de test (step >= h : les
    erreurs retenues ne se chevauchent pas, ce qui rend le test de significativité valable) ;
  - références : « le cours ne bouge pas » (marche aléatoire) et « rendement moyen du passé » (dérive).
Skill = 1 − RMSE(modèle) / RMSE(marche aléatoire), en FCFA comme dans train.py. Le test t apparié compare les
erreurs quadratiques du modèle et de la marche aléatoire : t > 1,96 = le modèle est significativement meilleur.

Prophet est une dépendance optionnelle (`pip install prophet`) : un modèle indisponible est signalé,
il n'arrête pas les autres.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit

from app.features.technical import ML_FEATURES
from app.ml.train import build_dataset, make_xgb

log = logging.getLogger(__name__)
MODELS = ("xgboost", "prophet")


@dataclass
class Fold:
    data: pd.DataFrame        # séances exploitables (variables + cible), triées par date, sans trou
    train: np.ndarray         # indices d'apprentissage
    origins: np.ndarray       # indices t à noter
    horizon: int
    dates: np.ndarray | None = None   # dates de TOUTES les séances (y compris les h dernières, sans cible) ; index = data["_row"]


# ------------------------------------------------------------------ modèles : Fold -> prévisions du rendement
def pred_xgboost(f: Fold, features: list[str] | None = None) -> np.ndarray:
    cols = features or ML_FEATURES
    model = make_xgb().fit(f.data.iloc[f.train][cols], f.data["target"].to_numpy()[f.train])
    return model.predict(f.data.iloc[f.origins][cols])


def pred_prophet(f: Fold, window: int = 750) -> np.ndarray:
    """Prophet réajusté à chaque origine sur les `window` dernières séances connues (log-cours).

    Prévision = yhat(date de t+h) − yhat(date de t) : la variation de tendance/saisonnalité que Prophet attend, sans
    utiliser le cours observé à t. Aucune information postérieure à t n'entre dans l'ajustement.
    """
    from prophet import Prophet  # import tardif : dépendance optionnelle
    logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
    logging.getLogger("prophet").setLevel(logging.WARNING)
    d = f.data
    logp = np.log(d["close"].astype(float).to_numpy())
    dates = pd.to_datetime(d["session_date"]).to_numpy()
    rows = d["_row"].to_numpy() if "_row" in d else np.arange(len(d))
    all_dates = pd.to_datetime(f.dates).to_numpy() if f.dates is not None else dates
    out = np.zeros(len(f.origins))
    for k, o in enumerate(f.origins):
        lo = max(0, o + 1 - window)
        hist = pd.DataFrame({"ds": dates[lo:o + 1], "y": logp[lo:o + 1]})
        m = Prophet(daily_seasonality=False, weekly_seasonality=False,
                    yearly_seasonality=len(hist) >= 500, uncertainty_samples=0)
        m.fit(hist)
        # la date de t+h existe dans la série brute même si la ligne t+h n'a pas de cible (h dernières séances)
        yhat = m.predict(pd.DataFrame({"ds": [all_dates[rows[o]], all_dates[rows[o] + f.horizon]]}))["yhat"].to_numpy()
        out[k] = yhat[1] - yhat[0]
    return out


REGISTRY: dict[str, Callable[[Fold], np.ndarray]] = {"xgboost": pred_xgboost, "prophet": pred_prophet}


# ------------------------------------------------------------------ protocole
def folds(data: pd.DataFrame, horizon: int, n_splits: int = 5, step: int = 20,
          dates: np.ndarray | None = None) -> list[Fold]:
    step = max(step, horizon)
    out = []
    for tr, te in TimeSeriesSplit(n_splits=n_splits, gap=horizon).split(data):
        out.append(Fold(data=data, train=tr, origins=te[::step], horizon=horizon, dates=dates))
    return out


def _skill(close, y, pred, naive_pred) -> dict:
    actual = close * np.exp(y)
    e_m = (actual - close * np.exp(pred)) ** 2
    e_n = (actual - close * np.exp(naive_pred)) ** 2
    d = e_m - e_n                           # < 0 : le modèle fait mieux que la marche aléatoire
    t = float(-d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))) if len(d) > 2 and d.std(ddof=1) > 0 else 0.0
    return {"skill": float(1 - np.sqrt(e_m.mean() / e_n.mean())), "t": t}


def run_benchmark(frame: pd.DataFrame, horizon: int = 5, models: tuple[str, ...] = MODELS, n_splits: int = 5,
                  step: int = 20, extra: pd.DataFrame | None = None,
                  registry: dict[str, Callable[[Fold], np.ndarray]] | None = None) -> dict:
    """Retourne {'n_origins', 'results': {modèle: {skill, t} | {'erreur': str}}} pour UN titre."""
    registry = registry or REGISTRY
    ds = build_dataset(frame, horizon, extra)
    ds = ds.reset_index(drop=True).assign(_row=lambda x: np.arange(len(x)))
    data = ds.dropna(subset=ML_FEATURES + ["target"]).reset_index(drop=True)
    fl = folds(data, horizon, n_splits, step, dates=ds["session_date"].to_numpy())
    y_all = data["target"].to_numpy()
    close = data["close"].to_numpy(dtype=float)
    idx = np.concatenate([f.origins for f in fl])
    preds: dict[str, np.ndarray] = {"drift": np.concatenate([np.full(len(f.origins), y_all[f.train].mean()) for f in fl])}
    errors: dict[str, str] = {}
    for name in models:
        try:
            preds[name] = np.concatenate([registry[name](f) for f in fl])
        except ImportError as err:
            errors[name] = f"indisponible ({err})"
        except Exception as err:  # noqa: BLE001 - un modèle en échec ne bloque pas les autres
            errors[name] = f"échec : {str(err)[:80]}"
            log.warning("modèle %s : %s", name, err)
    naive = np.zeros(len(idx))
    results = {n: _skill(close[idx], y_all[idx], p, naive) for n, p in preds.items()}
    results.update({n: {"erreur": e} for n, e in errors.items()})
    return {"n_origins": int(len(idx)), "n_obs": int(len(data)), "results": results}
