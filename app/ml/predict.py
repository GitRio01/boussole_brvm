"""Prévision à partir d'un artefact entraîné (utilisé par l'API /predict/{ticker})."""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app.config import settings
from app.features.technical import add_technical_indicators


# Après une publication d'une société, l'amplitude des variations est ~1,20 fois celle d'avant (étude d'événements,
# 970 documents, p ≈ 0 même en comparant au même mois). On élargit donc l'intervalle de 20 % pendant 7 jours.
WIDEN_AFTER_DOCUMENT = 1.2
RECENT_DAYS = 7


def artifact_path(ticker: str, horizon: int) -> Path:
    return settings.model_path / f"{ticker.upper()}_h{horizon}.joblib"


def load_artifact(ticker: str, horizon: int) -> dict:
    path = artifact_path(ticker, horizon)
    if not path.exists():
        raise FileNotFoundError(path)
    return joblib.load(path)


def predict_from_history(artifact: dict, history: pd.DataFrame, widen: float = 1.0) -> dict:
    """Prévoit le cours à J+horizon à partir de l'historique le plus récent.

    `history` : colonnes session_date, close, volume (au moins ~60 séances pour calculer les
    indicateurs ; la dernière ligne est la séance la plus récente).
    `widen` > 1 élargit l'intervalle (largeur des résidus × widen) : après une publication, l'étude d'événements
    mesure des variations ~20 % plus amples (voir WIDEN_AFTER_DOCUMENT). La valeur centrale ne change pas.
    """
    df = add_technical_indicators(history)
    last = df.iloc[-1]
    features = artifact["features"]
    if last[features].isna().any():
        raise ValueError("Historique trop court ou trop incomplet pour calculer les indicateurs.")

    if artifact["model_name"] == "xgboost":
        ret = float(artifact["model"].predict(df[features].iloc[[-1]])[0])
    else:  # modèle « naïf » : le cours ne bouge pas
        ret = 0.0
    close = float(last["close"])
    last_date = pd.Timestamp(last["session_date"])
    horizon = int(artifact["horizon"])
    return {
        "last_date": last_date.date().isoformat(),
        # Approximation : h jours ouvrés après la dernière séance (les jours fériés ne sont pas gérés).
        "target_date": (last_date + pd.offsets.BDay(horizon)).date().isoformat(),
        "last_close": close,
        "predicted_close": close * float(np.exp(ret)),
        "lower_90": close * float(np.exp(ret + widen * artifact["residual_q_low"])),
        "upper_90": close * float(np.exp(ret + widen * artifact["residual_q_high"])),
        "model": artifact["model_name"],
        "horizon": horizon,
        "skill_vs_naive": artifact["report"]["skill_vs_naive"],
        "interval_coverage": artifact["report"].get("interval_coverage_last_fold", {}).get(artifact["model_name"]),
        "metrics": artifact["report"]["metrics"][artifact["model_name"]],
        "trained_at": artifact["trained_at"],
    }
