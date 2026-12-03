"""Ajustement des cours pour les fractionnements + détection de sauts suspects.

Pourquoi : un fractionnement 10 pour 1 fait passer un cours de 44 700 à 4 470 sans aucune
variation économique. Sans ajustement, le modèle verrait un rendement de -90 % (cas réel de
SNTS.SN le 26/10/2026). On exprime donc tout l'historique en « unités actuelles » :
cours antérieur / ratio, volume antérieur x ratio.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CorporateAction, Instrument, MarketPrice

PRICE_COLS = ("open", "high", "low", "close")


def adjust_for_splits(frame: pd.DataFrame, actions: list[tuple]) -> pd.DataFrame:
    """`actions` : liste de (date, ratio). Les séances STRICTEMENT avant `date` sont ajustées."""
    out = frame.copy()
    out["session_date"] = pd.to_datetime(out["session_date"])
    for action_date, ratio in sorted(actions, key=lambda a: a[0]):
        if not ratio or ratio <= 0 or ratio == 1:
            continue
        before = out["session_date"] < pd.Timestamp(action_date)
        for col in PRICE_COLS:
            if col in out.columns:
                out.loc[before, col] = out.loc[before, col] / ratio
        if "volume" in out.columns:
            out.loc[before, "volume"] = (out.loc[before, "volume"] * ratio).round()
    return out


def load_adjusted_history(db: Session, ticker: str, limit: int | None = None) -> pd.DataFrame:
    """Historique d'un titre (colonnes session_date, close, volume) ajusté des fractionnements."""
    inst = db.scalar(select(Instrument).where(Instrument.ticker == ticker.upper()))
    if inst is None:
        raise ValueError(f"Titre inconnu : {ticker}")
    stmt = (select(MarketPrice.session_date, MarketPrice.close, MarketPrice.volume)
            .where(MarketPrice.instrument_id == inst.id).order_by(MarketPrice.session_date))
    frame = pd.DataFrame(db.execute(stmt).all(), columns=["session_date", "close", "volume"])
    actions = [(a.action_date, a.ratio) for a in db.scalars(
        select(CorporateAction).where(CorporateAction.instrument_id == inst.id, CorporateAction.kind == "split"))]
    frame = adjust_for_splits(frame, actions)
    return frame.tail(limit).reset_index(drop=True) if limit else frame


def detect_jump_candidates(frame: pd.DataFrame, threshold: float = 0.35) -> pd.DataFrame:
    """Sauts quotidiens |rendement| > seuil, avec le ratio proche d'un entier (indice de fractionnement).

    Ne corrige rien : signale pour vérification humaine (ex. FTSC.CI, ~+40 %).
    """
    f = frame.sort_values("session_date")
    ratio = f["close"] / f["close"].shift(1)
    mask = (ratio - 1).abs() > threshold
    out = f.loc[mask, ["session_date", "close"]].copy()
    out["ratio_prec"] = ratio[mask].round(3)
    out["ratio_entier_proche"] = [bool(r > 1 and abs(r - round(r)) < 0.08 * r) or
                                  bool(r < 1 and abs(1 / r - round(1 / r)) < 0.08 / r)
                                  for r in out["ratio_prec"]]
    return out.reset_index(drop=True)
