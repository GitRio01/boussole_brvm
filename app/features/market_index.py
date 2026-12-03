"""Variables « indices de marché » : ce que fait l'ensemble du marché (BRVM Composite, BRVM 30) le jour t.

Calculées uniquement avec la clôture de l'indice à la séance t (information connue en même temps que le cours du titre).
Jointes sur session_date ; une date sans cotation de l'indice reste vide (XGBoost accepte les valeurs manquantes).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

INDEX_TICKERS = ("BRVMC", "BRVM30")
INDEX_FEATURES = ["idx_ret_1", "idx_ret_5", "idx_ret_20", "idx_vol_20", "rel_ret_20"]

# Les 7 familles demandées : rendements passés, volume, RSI, MACD, moyennes mobiles, volatilité, indices de marché.
USER_BASE = [
    "ret_1", "ret_5", "ret_20",                       # rendements passés
    "volume_ratio_20",                                # volume
    "rsi_14",                                         # RSI
    "macd_rel", "macd_hist_rel",                      # MACD
    "dist_sma_10", "dist_sma_20", "dist_sma_50",      # moyennes mobiles
    "vol_20",                                         # volatilité
]
USER_FEATURES = USER_BASE + INDEX_FEATURES


def index_features(dates: pd.Series, index_frame: pd.DataFrame) -> pd.DataFrame:
    """Rendements 1/5/20 séances et volatilité 20 séances de l'indice, alignés sur `dates` (session_date du titre)."""
    f = index_frame.sort_values("session_date")
    close = f["close"].astype(float).reset_index(drop=True)
    out = pd.DataFrame({"session_date": pd.to_datetime(f["session_date"]).astype("datetime64[ns]").reset_index(drop=True)})
    out["idx_ret_1"] = close.pct_change(1)
    out["idx_ret_5"] = close.pct_change(5)
    out["idx_ret_20"] = close.pct_change(20)
    out["idx_vol_20"] = out["idx_ret_1"].rolling(20, min_periods=20).std()
    base = pd.DataFrame({"session_date": pd.to_datetime(dates).astype("datetime64[ns]")})
    return base.merge(out.replace([np.inf, -np.inf], np.nan), on="session_date", how="left")


def add_relative(dataset: pd.DataFrame) -> pd.DataFrame:
    """Force relative : rendement 20 séances du titre moins celui de l'indice."""
    d = dataset.copy()
    d["rel_ret_20"] = d["ret_20"] - d["idx_ret_20"]
    return d
