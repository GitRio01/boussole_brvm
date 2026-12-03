"""Indicateurs techniques (SMA, EMA, RSI, MACD, Bollinger) et variables « sans échelle ».

Corrections par rapport au socle de départ :
  1. Les calculs étaient faits sur tout le tableau d'un coup : avec plusieurs titres, la moyenne
     mobile de la 1re séance de SNTS mélangeait les derniers cours d'ABJC. Tout est maintenant
     calculé TITRE PAR TITRE (groupby).
  2. Le RSI utilisait une moyenne simple ; on applique la définition de Wilder (lissage exponentiel).
  3. On ajoute des variables RELATIVES (écart au cours, rendements, volatilité) : les niveaux
     absolus (SMA en FCFA) ne se comparent pas d'un titre à l'autre et empêchent le modèle de
     généraliser (un arbre de décision ne sait pas extrapoler hors de la plage de prix vue).
  4. Indicateurs de liquidité (part de séances sans variation) : sur la BRVM ~30 % des séances
     n'ont aucune variation ; une moyenne mobile y est trompeuse, il faut pouvoir le mesurer.

Seules des informations connues à la clôture de la séance t sont utilisées (aucune fenêtre ne
regarde vers le futur).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Variables sans échelle utilisées par le modèle (voir app/ml/train.py).
ML_FEATURES = [
    "ret_1", "ret_5", "ret_20",
    "dist_sma_10", "dist_sma_20", "dist_sma_50",
    "macd_rel", "macd_hist_rel", "rsi_14",
    "bb_pctb", "bb_width", "vol_20",
    "zero_ret_ratio_20", "volume_ratio_20",
]


def _rsi_wilder(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    return rsi.where(loss != 0, 100.0).where(gain.notna())  # aucune baisse sur la fenêtre -> RSI = 100


def _indicators_one(df: pd.DataFrame) -> pd.DataFrame:
    """Indicateurs pour UN seul titre, trié par date."""
    close, volume = df["close"].astype(float), df["volume"].astype(float)
    out = pd.DataFrame(index=df.index)

    out["ret_1"] = close.pct_change(1)
    out["ret_5"] = close.pct_change(5)
    out["ret_20"] = close.pct_change(20)

    for n in (5, 10, 20, 50):
        out[f"sma_{n}"] = close.rolling(n, min_periods=n).mean()
    out["ema_12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
    out["ema_26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()
    out["macd"] = out["ema_12"] - out["ema_26"]
    out["macd_signal"] = out["macd"].ewm(span=9, adjust=False, min_periods=9).mean()
    out["macd_hist"] = out["macd"] - out["macd_signal"]
    out["rsi_14"] = _rsi_wilder(close, 14)

    std20 = close.rolling(20, min_periods=20).std()
    out["bb_mid"] = out["sma_20"]
    out["bb_upper"] = out["sma_20"] + 2 * std20
    out["bb_lower"] = out["sma_20"] - 2 * std20
    band = (out["bb_upper"] - out["bb_lower"]).replace(0, np.nan)
    out["bb_pctb"] = (close - out["bb_lower"]) / band          # position dans les bandes (0 = bas, 1 = haut)
    out["bb_width"] = band / out["sma_20"]                     # largeur relative des bandes

    # Variables relatives (sans unité)
    for n in (10, 20, 50):
        out[f"dist_sma_{n}"] = close / out[f"sma_{n}"] - 1
    out["macd_rel"] = out["macd"] / close
    out["macd_hist_rel"] = out["macd_hist"] / close
    out["vol_20"] = out["ret_1"].rolling(20, min_periods=20).std()
    # Liquidité : part des 20 dernières séances sans aucune variation de cours.
    out["zero_ret_ratio_20"] = (out["ret_1"] == 0).astype(float).where(out["ret_1"].notna()).rolling(20, min_periods=20).mean()
    vol_mean = volume.rolling(20, min_periods=20).mean().replace(0, np.nan)
    out["volume_ratio_20"] = (volume / vol_mean).clip(upper=20)  # plafonné : un jour de bloc ne doit pas écraser le reste
    return out.replace([np.inf, -np.inf], np.nan)


def add_technical_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les indicateurs à un DataFrame de cours.

    Colonnes requises : session_date, close, volume (optionnel). `ticker` est optionnel : s'il est
    absent, le tableau est traité comme un seul titre. Le résultat est trié par (ticker, date).
    """
    df = frame.copy()
    single = "ticker" not in df.columns
    if single:
        df["ticker"] = "_"
    if "volume" not in df.columns:
        df["volume"] = 0
    df["session_date"] = pd.to_datetime(df["session_date"])
    df = df.sort_values(["ticker", "session_date"]).reset_index(drop=True)

    parts = [_indicators_one(g) for _, g in df.groupby("ticker", sort=False)]
    result = pd.concat([df, pd.concat(parts)], axis=1)
    return result.drop(columns="ticker") if single else result
