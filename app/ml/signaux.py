"""Signaux de retournement et leur fiabilité mesurée sur l'historique.

Un signal (ex. « le RSI repasse au-dessus de 30 ») n'est jamais présenté sans son bilan : à chaque fois qu'il s'est produit dans le passé,
le cours a-t-il évolué dans le sens annoncé à 20 séances, plus souvent que d'habitude ? Le test est binomial, sur des occurrences espacées d'au
moins 10 séances. Un signal sans preuve statistique est affiché comme tel (« non démontré »), un signal qui a fait l'inverse aussi (« contraire »).
Rien ici n'est une recommandation d'achat ou de vente.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import binomtest

HORIZON = 20          # séances sur lesquelles on juge un signal
ESPACEMENT = 10       # séances minimales entre deux occurrences retenues (évite de compter 5 fois le même épisode)
N_MIN = 10            # en dessous, l'échantillon est trop petit pour conclure
SEUIL_P = 0.05


@dataclass(frozen=True)
class Signal:
    id: str
    sens: str          # "haussier" | "baissier"
    libelle: str


SIGNAUX = [
    Signal("rsi_sortie_survente", "haussier", "RSI repasse au-dessus de 30 (sortie de survente)"),
    Signal("rsi_sortie_surachat", "baissier", "RSI repasse sous 70 (sortie de surachat)"),
    Signal("macd_haussier", "haussier", "MACD croise sa ligne de signal à la hausse"),
    Signal("macd_baissier", "baissier", "MACD croise sa ligne de signal à la baisse"),
    Signal("bollinger_rebond", "haussier", "Retour dans les bandes de Bollinger par le bas"),
    Signal("bollinger_retour_haut", "baissier", "Retour dans les bandes de Bollinger par le haut"),
    Signal("mm50_franchie_hausse", "haussier", "Le cours repasse au-dessus de sa moyenne mobile 50 jours"),
    Signal("mm50_franchie_baisse", "baissier", "Le cours passe sous sa moyenne mobile 50 jours"),
    Signal("croix_doree", "haussier", "Moyenne 50 j croise la 200 j à la hausse (« croix dorée »)"),
    Signal("croix_de_la_mort", "baissier", "Moyenne 50 j croise la 200 j à la baisse (« croix de la mort »)"),
]
PAR_ID = {s.id: s for s in SIGNAUX}


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    perte = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rsi = 100 - 100 / (1 + gain / perte.replace(0, np.nan))
    return rsi.where(perte != 0, 100.0).where(gain.notna())


def _croise_haut(a: pd.Series, b: pd.Series) -> pd.Series:
    return ((a > b) & (a.shift() <= b.shift())).fillna(False)


def _croise_bas(a: pd.Series, b: pd.Series) -> pd.Series:
    return ((a < b) & (a.shift() >= b.shift())).fillna(False)


def indicateurs(close: pd.Series) -> pd.DataFrame:
    c = close.astype(float)
    ema12, ema26 = c.ewm(span=12, adjust=False, min_periods=12).mean(), c.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = ema12 - ema26
    sma20 = c.rolling(20, min_periods=20).mean()
    std20 = c.rolling(20, min_periods=20).std()
    return pd.DataFrame({"close": c, "rsi": _rsi(c), "macd": macd, "macd_sig": macd.ewm(span=9, adjust=False, min_periods=9).mean(),
                         "sma20": sma20, "sma50": c.rolling(50, min_periods=50).mean(), "sma200": c.rolling(200, min_periods=200).mean(),
                         "bb_haut": sma20 + 2 * std20, "bb_bas": sma20 - 2 * std20})


def evenements(ind: pd.DataFrame) -> dict[str, pd.Series]:
    """{id du signal : booléen par séance}."""
    c = ind["close"]
    return {
        "rsi_sortie_survente": _croise_haut(ind["rsi"], pd.Series(30.0, index=ind.index)),
        "rsi_sortie_surachat": _croise_bas(ind["rsi"], pd.Series(70.0, index=ind.index)),
        "macd_haussier": _croise_haut(ind["macd"], ind["macd_sig"]),
        "macd_baissier": _croise_bas(ind["macd"], ind["macd_sig"]),
        "bollinger_rebond": ((c.shift() < ind["bb_bas"].shift()) & (c >= ind["bb_bas"])).fillna(False),
        "bollinger_retour_haut": ((c.shift() > ind["bb_haut"].shift()) & (c <= ind["bb_haut"])).fillna(False),
        "mm50_franchie_hausse": _croise_haut(c, ind["sma50"]),
        "mm50_franchie_baisse": _croise_bas(c, ind["sma50"]),
        "croix_doree": _croise_haut(ind["sma50"], ind["sma200"]),
        "croix_de_la_mort": _croise_bas(ind["sma50"], ind["sma200"]),
    }


def _espacer(idx: np.ndarray, gap: int = ESPACEMENT) -> np.ndarray:
    out, dernier = [], -10**9
    for i in idx:
        if i - dernier >= gap:
            out.append(i)
            dernier = i
    return np.array(out, dtype=int)


def _succes(fwd: np.ndarray, sens: str) -> np.ndarray:
    return fwd > 0 if sens == "haussier" else fwd < 0


def comptes(close: np.ndarray, evt: pd.Series, sens: str, h: int = HORIZON) -> dict:
    """Pour un titre et un signal : occurrences espacées, succès, rendement médian à h séances et fréquence de base du même « succès »."""
    n = len(close)
    fwd = np.full(n, np.nan)
    if n > h:
        fwd[:-h] = close[h:] / close[:-h] - 1
    valides = ~np.isnan(fwd)
    base = float(_succes(fwd[valides], sens).mean()) if valides.any() else None
    idx = _espacer(np.flatnonzero(evt.to_numpy() & valides))
    k = int(_succes(fwd[idx], sens).sum()) if len(idx) else 0
    return {"n": int(len(idx)), "k": k, "base": base, "rend_median": float(np.median(fwd[idx])) if len(idx) else None}


def verdict(n: int, k: int, base: float | None) -> dict:
    """Taux de succès, fréquence de base et niveau de preuve. `base` : pour un test groupé, somme des attendus / n."""
    if not n or base is None:
        return {"n": n, "taux": None, "base": base, "p": None, "niveau": "insuffisant"}
    taux = k / n
    if n < N_MIN:
        return {"n": n, "taux": round(taux, 3), "base": round(base, 3), "p": None, "niveau": "insuffisant"}
    p_plus = binomtest(k, n, min(max(base, 1e-6), 1 - 1e-6), alternative="greater").pvalue
    p_moins = binomtest(k, n, min(max(base, 1e-6), 1 - 1e-6), alternative="less").pvalue
    niveau = "significatif" if p_plus < SEUIL_P else "contraire" if p_moins < SEUIL_P else "non démontré"
    return {"n": n, "taux": round(taux, 3), "base": round(base, 3), "p": round(float(p_plus), 4), "niveau": niveau}


def verdict_groupe(parts: list[dict]) -> dict:
    """Regroupe plusieurs titres : les succès attendus au hasard sont la somme n_t × base_t (test binomial approché par la base moyenne pondérée)."""
    parts = [p for p in parts if p["n"] and p["base"] is not None]
    n = sum(p["n"] for p in parts)
    if not n:
        return {"n": 0, "taux": None, "base": None, "p": None, "niveau": "insuffisant", "rend_median": None}
    k = sum(p["k"] for p in parts)
    base = sum(p["n"] * p["base"] for p in parts) / n
    v = verdict(n, k, base)
    rend = [p["rend_median"] for p in parts for _ in range(p["n"]) if p["rend_median"] is not None]
    v["rend_median"] = round(float(np.median(rend)), 4) if rend else None
    return v


def signaux_titre(close: pd.Series) -> dict:
    """{id: {"evt": Series, "comptes": dict}} pour un titre."""
    ind = indicateurs(close)
    ev = evenements(ind)
    arr = close.to_numpy(dtype=float)
    return {s.id: {"evt": ev[s.id], "comptes": comptes(arr, ev[s.id], s.sens)} for s in SIGNAUX}, ind


def tendance(ind: pd.DataFrame) -> dict:
    """État de tendance d'après la position du cours et de la moyenne 50 j par rapport à la moyenne 200 j (descriptif)."""
    d = ind.iloc[-1]
    if math.isnan(d["sma200"]) or math.isnan(d["sma50"]):
        return {"etat": "indéterminée", "detail": "moins de 200 séances d'historique"}
    haut, bas = d["close"] > d["sma200"], d["close"] < d["sma200"]
    if haut and d["sma50"] > d["sma200"]:
        etat = "haussière"
    elif bas and d["sma50"] < d["sma200"]:
        etat = "baissière"
    else:
        etat = "mixte"
    pente = ind["sma200"].iloc[-1] / ind["sma200"].iloc[-21] - 1 if len(ind) > 221 and not math.isnan(ind["sma200"].iloc[-21]) else None
    return {"etat": etat, "ecart_mm200_pct": round(float((d["close"] / d["sma200"] - 1) * 100), 1),
            "ecart_mm50_pct": round(float((d["close"] / d["sma50"] - 1) * 100), 1), "pente_mm200_pct_20s": None if pente is None else round(float(pente * 100), 2)}
