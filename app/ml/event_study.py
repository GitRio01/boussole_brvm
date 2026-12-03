"""Étude d'événements : les avis / communiqués / publications font-ils bouger le cours ?

Pour chaque document lié à un titre, on mesure autour de la 1re séance suivant sa publication (J0) :
  - le rendement anormal cumulé (CAR) = rendement du titre − rendement moyen du marché (moyenne des titres cotés),
    sur [0,+1], [0,+5] et, pour détecter une fuite / un effet anticipé, sur [-5,-1] ;
  - le « ratio d'agitation » = amplitude moyenne |rendement anormal| sur [0,+5] / amplitude sur [-65,-6].
Le test est calibré par PLACEBO : mêmes titres, dates tirées au hasard. Un effet n'est retenu que s'il sort de ce
que le hasard produit (p-valeur empirique), pas d'après une simple t-stat (titres peu liquides : lois non normales).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOWS = {"car_m5_m1": (-5, -1), "car_0_1": (0, 1), "car_0_5": (0, 5)}
PRE = (-65, -6)


def abnormal_returns(closes: dict[str, pd.DataFrame], market_adjust: bool = True) -> pd.DataFrame:
    """Rendements log quotidiens anormaux (titre − marché), séances en lignes, titres en colonnes.

    market_adjust=False : rendements bruts (pour étudier un indice, qui EST le marché)."""
    cols = {}
    for t, f in closes.items():
        s = f.assign(session_date=pd.to_datetime(f["session_date"]).astype("datetime64[ns]")).set_index("session_date")["close"]
        s = s[s > 0]
        cols[t] = np.log(s).diff()
    r = pd.DataFrame(cols).sort_index()
    return r.sub(r.mean(axis=1), axis=0) if market_adjust else r


def event_metrics(ar: pd.DataFrame, ticker: str, when) -> dict | None:
    """Mesures pour un événement ; None si l'historique est insuffisant autour de J0."""
    if ticker not in ar.columns:
        return None
    s = ar[ticker].dropna()
    idx = s.index
    pos = idx.searchsorted(pd.Timestamp(when).normalize())            # 1re séance >= date de publication
    if pos - 65 < 0 or pos + 5 >= len(idx):
        return None
    v = s.to_numpy()
    out = {k: float(v[pos + a:pos + b + 1].sum()) for k, (a, b) in WINDOWS.items()}
    pre = np.abs(v[pos + PRE[0]:pos + PRE[1] + 1]).mean()
    out["agitation"] = float(np.abs(v[pos:pos + 6]).mean() / pre) if pre > 0 else np.nan
    return out


def measure(ar: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for e in events.itertuples():
        m = event_metrics(ar, e.ticker, e.date)
        if m:
            rows.append({"ticker": e.ticker, "date": e.date, "doc_type": e.doc_type, **m})
    return pd.DataFrame(rows)


def placebo(ar: pd.DataFrame, events: pd.DataFrame, n_draws: int = 300, seed: int = 0, match: str = "annee") -> pd.DataFrame:
    """Même nombre d'événements, mêmes titres, dates tirées au hasard dans la MÊME année (match="annee"),
    la même année et le même mois (match="mois") ou n'importe où (match="aucun").
    L'appariement évite de confondre « publication » et « période agitée / saison des assemblées »."""
    rng = np.random.default_rng(seed)
    idx = {t: ar[t].dropna().index for t in events["ticker"].unique() if t in ar.columns}
    pools = []
    for e in events.itertuples():
        if e.ticker not in idx:
            continue
        ix = idx[e.ticker]
        ok = np.arange(len(ix))
        ok = ok[(ok >= 65) & (ok < len(ix) - 6)]
        d = pd.Timestamp(e.date)
        if match in ("annee", "mois"):
            keep = ix[ok].year == d.year
            if match == "mois":
                keep &= ix[ok].month == d.month
            ok = ok[keep]
        if len(ok) >= 3:
            pools.append((e.ticker, ix, ok))
    rows = []
    for _ in range(n_draws):
        sims = []
        for t, ix, ok in pools:
            m = event_metrics(ar, t, ix[ok[rng.integers(len(ok))]])
            if m:
                sims.append(m)
        if sims:
            d = pd.DataFrame(sims)
            rows.append({"car_m5_m1": d["car_m5_m1"].mean(), "car_0_1": d["car_0_1"].mean(), "car_0_5": d["car_0_5"].mean(),
                         "abs_car_0_5": d["car_0_5"].abs().mean(), "agitation": d["agitation"].mean()})
    return pd.DataFrame(rows)


def summarize(measured: pd.DataFrame, null: pd.DataFrame) -> dict:
    """Moyennes observées + p-valeur empirique contre le placebo (bilatérale pour les CAR, unilatérale pour l'agitation)."""
    def p_two(x, ref):
        ref = ref.dropna()
        return float((np.abs(ref) >= abs(x)).mean()) if len(ref) else np.nan

    n = len(measured)
    if n == 0:
        return {"n": 0}
    out = {"n": n}
    for k in ("car_m5_m1", "car_0_1", "car_0_5"):
        out[k] = float(measured[k].mean())
        out[k + "_p"] = p_two(out[k], null[k] if k in null else pd.Series(dtype=float))
    out["abs_car_0_5"] = float(measured["car_0_5"].abs().mean())
    out["abs_car_0_5_p"] = float((null["abs_car_0_5"] >= out["abs_car_0_5"]).mean()) if "abs_car_0_5" in null else np.nan
    out["agitation"] = float(measured["agitation"].mean())
    out["agitation_p"] = float((null["agitation"] >= out["agitation"]).mean()) if "agitation" in null else np.nan
    return out
