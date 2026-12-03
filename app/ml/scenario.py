"""Scénario de risque à horizon libre (20, 60 séances...) : aucune direction annoncée.

À 5 séances aucun modèle ne bat « le cours ne bouge pas ». À plus long terme on n'a pas assez d'exemples indépendants
pour entraîner un modèle sérieux (60 séances : une quarantaine de points séparés pour dix ans). On donne donc ce que
les données permettent : la valeur centrale = dernier cours, et un intervalle à 90 % tiré de la distribution
historique des variations du titre sur le même nombre de séances. La fiabilité est mesurée hors échantillon :
quantiles calculés sur les 70 % les plus anciens, fréquence de couverture mesurée sur les 30 % les plus récents.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

MIN_SAMPLES = 100  # variations (chevauchantes) minimales pour estimer des quantiles à 5 % / 95 %


def scenario_from_history(history: pd.DataFrame, horizon: int, widen: float = 1.0) -> dict:
    """`history` : colonnes session_date, close (ordre chronologique). Lève ValueError si l'historique est trop court."""
    closes = pd.to_numeric(history["close"], errors="coerce").dropna().to_numpy(dtype=float)
    closes = closes[closes > 0]
    if horizon < 1:
        raise ValueError("L'horizon doit être d'au moins 1 séance.")
    rets = np.log(closes[horizon:] / closes[:-horizon]) if len(closes) > horizon else np.array([])
    if len(rets) < MIN_SAMPLES:
        raise ValueError(f"Historique trop court pour un scénario à {horizon} séances "
                         f"({len(rets)} variations, minimum {MIN_SAMPLES}).")
    cut = int(len(rets) * 0.7)
    q_lo_fit, q_hi_fit = np.quantile(rets[:cut], [0.05, 0.95])
    test = rets[cut:]
    coverage = float(np.mean((test >= q_lo_fit) & (test <= q_hi_fit))) if len(test) else None
    q_lo, q_hi = np.quantile(rets, [0.05, 0.95])
    last_date = pd.Timestamp(history["session_date"].iloc[-1])
    close = float(closes[-1])
    return {
        "last_date": last_date.date().isoformat(),
        "target_date": (last_date + pd.offsets.BDay(horizon)).date().isoformat(),
        "last_close": close,
        "predicted_close": close,
        "lower_90": close * float(np.exp(widen * min(q_lo, 0.0))),
        "upper_90": close * float(np.exp(widen * max(q_hi, 0.0))),
        "horizon": int(horizon),
        "interval_coverage": coverage,
        "n_samples": int(len(rets)),
    }


def scenario_par_volatilite(history: pd.DataFrame, horizon: int, widen: float = 1.0) -> dict:
    """Repli quand l'historique est trop court pour mesurer directement les variations à cet horizon : on part de la volatilité des
    variations quotidiennes (écart-type des rendements logarithmiques) et on l'étend par la racine de la durée. Aucune tendance :
    marge symétrique autour du cours actuel (en logarithmes). Plus approximatif que la mesure directe ; sans test de couverture."""
    closes = pd.to_numeric(history["close"], errors="coerce").dropna().to_numpy(dtype=float)
    closes = closes[closes > 0]
    if horizon < 1:
        raise ValueError("L'horizon doit être d'au moins 1 séance.")
    rets = np.diff(np.log(closes))
    if len(rets) < 60:
        raise ValueError(f"Historique trop court ({len(rets)} variations quotidiennes, minimum 60).")
    sigma = float(np.std(rets, ddof=1)) * math.sqrt(horizon)
    last_date = pd.Timestamp(history["session_date"].iloc[-1])
    close = float(closes[-1])
    return {
        "last_date": last_date.date().isoformat(),
        "target_date": (last_date + pd.offsets.BDay(horizon)).date().isoformat(),
        "last_close": close, "predicted_close": close,
        "lower_90": close * float(np.exp(-widen * 1.645 * sigma)),
        "upper_90": close * float(np.exp(widen * 1.645 * sigma)),
        "horizon": int(horizon), "interval_coverage": None, "n_samples": int(len(rets)), "par_volatilite": True,
    }
