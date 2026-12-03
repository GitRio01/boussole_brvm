"""Variables « alternatives » : actualités, documents et séries BCEAO alignés sur les séances (étape 4).

RÈGLE ANTI-FUITE : à la séance t on n'utilise que ce qui était connu AVANT t.
  - texte : un article ou document publié le jour d est disponible à partir de la séance d+1 (on ne sait pas
    s'il est sorti avant ou après la clôture) ;
  - macro : une série de date d'observation d n'est disponible qu'à d + délai de publication
    (taux directeurs : 1 jour ; interbancaire hebdomadaire : 7 jours ; moyenne mensuelle : 30 jours).
Les valeurs manquantes restent NaN (XGBoost les gère) : on n'invente pas de 0 pour une série qui n'existait pas.
Les dividendes ne sont pas datés (seulement l'année) : ils ne sont pas utilisés ici pour éviter une fuite.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TEXT_FEATURES = ["news_n_7", "news_n_30", "news_sent_30", "doc_n_30", "days_since_doc", "mkt_news_n_7", "mkt_sent_7"]
MACRO_FEATURES = ["macro_taux_pm", "macro_taux_pm_chg_90", "macro_tmm", "macro_ib_taux", "macro_ib_montant"]
ALT_FEATURES = TEXT_FEATURES + MACRO_FEATURES

# série -> (nom de variable, délai de publication en jours)
MACRO_SERIES = {
    "bceao_taux_pret_marginal": ("macro_taux_pm", 1),
    "bceao_tmm_mensuel": ("macro_tmm", 30),
    "interbancaire_taux_moyen_pondere": ("macro_ib_taux", 7),
    "interbancaire_montant_total": ("macro_ib_montant", 7),
}


def _dt(x) -> pd.Series | pd.DatetimeIndex:
    """Dates en nanosecondes : pandas 3 garde l'unité d'origine (s, us...) et refuse de joindre deux unités différentes."""
    return pd.to_datetime(x).astype("datetime64[ns]")


def _window_stats(avail: np.ndarray, values: np.ndarray, sessions: np.ndarray, days: int):
    """Pour chaque séance : nombre d'événements et somme des valeurs dans ]t-days, t] (dates disponibles triées)."""
    order = np.argsort(avail)
    avail, values = avail[order], values[order]
    csum = np.concatenate([[0.0], np.cumsum(np.nan_to_num(values))])
    hi = np.searchsorted(avail, sessions, side="right")
    lo = np.searchsorted(avail, sessions - np.timedelta64(days, "D"), side="right")
    return (hi - lo).astype(float), csum[hi] - csum[lo]


def text_features(sessions: pd.Series, events: pd.DataFrame, market: pd.DataFrame) -> pd.DataFrame:
    """events : colonnes date, kind ('article'|'document'), sentiment ; market : date, sentiment (articles sur la BRVM)."""
    s = _dt(sessions).to_numpy()
    out = pd.DataFrame(index=range(len(s)))
    for col in TEXT_FEATURES:
        out[col] = 0.0
    ev = events.dropna(subset=["date"]) if len(events) else events
    if len(ev):
        avail = (_dt(ev["date"]).dt.normalize() + pd.Timedelta(days=1)).to_numpy()
        art = (ev["kind"] == "article").to_numpy()
        sent = ev["sentiment"].to_numpy(dtype=float)
        if art.any():
            out["news_n_7"], _ = _window_stats(avail[art], sent[art], s, 7)
            n30, sum30 = _window_stats(avail[art], sent[art], s, 30)
            out["news_n_30"] = n30
            out["news_sent_30"] = np.where(n30 > 0, sum30 / np.maximum(n30, 1), 0.0)
        if (~art).any():
            out["doc_n_30"], _ = _window_stats(avail[~art], np.zeros((~art).sum()), s, 30)
            da = np.sort(avail[~art])
            idx = np.searchsorted(da, s, side="right") - 1
            out["days_since_doc"] = np.where(idx >= 0, (s - da[np.clip(idx, 0, None)]) / np.timedelta64(1, "D"), np.nan)
        else:
            out["days_since_doc"] = np.nan
    else:
        out["days_since_doc"] = np.nan
    mk = market.dropna(subset=["date"]) if len(market) else market
    if len(mk):
        avail = (_dt(mk["date"]).dt.normalize() + pd.Timedelta(days=1)).to_numpy()
        n7, sum7 = _window_stats(avail, mk["sentiment"].to_numpy(dtype=float), s, 7)
        out["mkt_news_n_7"] = n7
        out["mkt_sent_7"] = np.where(n7 > 0, sum7 / np.maximum(n7, 1), 0.0)
    out["session_date"] = _dt(sessions).to_numpy()
    return out


def macro_features(sessions: pd.Series, macro: pd.DataFrame) -> pd.DataFrame:
    """macro : colonnes series, obs_date, value. Dernière valeur DISPONIBLE à la séance t (as-of, avec délai)."""
    base = pd.DataFrame({"session_date": _dt(sessions)}).sort_values("session_date")
    for series, (name, lag) in MACRO_SERIES.items():
        sub = macro[macro["series"] == series] if len(macro) else macro
        if len(sub):
            right = pd.DataFrame({"avail": _dt(sub["obs_date"]) + pd.Timedelta(days=lag),
                                  name: sub["value"].astype(float).to_numpy()}).sort_values("avail")
            base = pd.merge_asof(base, right, left_on="session_date", right_on="avail").drop(columns="avail")
        else:
            base[name] = np.nan
    # variation du taux de prêt marginal sur ~90 jours (changement de politique monétaire)
    pm = base["macro_taux_pm"]
    past = pd.merge_asof(base[["session_date"]], pd.DataFrame({
        "session_date": base["session_date"] + pd.Timedelta(days=90), "past": pm.to_numpy()}).sort_values("session_date"),
        on="session_date")
    base["macro_taux_pm_chg_90"] = pm.to_numpy() - past["past"].to_numpy()
    for c in MACRO_FEATURES:
        if c not in base:
            base[c] = np.nan
    return base[["session_date"] + MACRO_FEATURES].reset_index(drop=True)


def alt_features(sessions: pd.Series, events: pd.DataFrame, market: pd.DataFrame, macro: pd.DataFrame) -> pd.DataFrame:
    t = text_features(sessions, events, market)
    m = macro_features(sessions, macro)
    return t.merge(m, on="session_date", how="left")[["session_date"] + ALT_FEATURES]


# --- variables « ciblées » issues de l'étude d'événements (documents qui annoncent une période agitée) ---
FOCUS_FEATURES = ["ag_n_7", "doc_n_7", "days_since_event"]
AG_TYPES = ("convocations_ag", "projets_resolution")
EXCLUS_DOCS = ("bceao", "bulletin_mensuel", "stats_trimestrielles", "donnees_economiques", "boc")


def focus_features(sessions: pd.Series, docs: pd.DataFrame) -> pd.DataFrame:
    """docs : colonnes date, doc_type (documents liés au titre). Disponible à partir de J+1 (anti-fuite).

    ag_n_7 : convocations / projets de résolution des 7 derniers jours ; doc_n_7 : tout document de société (7 j) ;
    days_since_event : jours depuis le dernier document de société (NaN s'il n'y en a jamais eu).
    """
    s = _dt(sessions).to_numpy()
    out = pd.DataFrame({"session_date": s, "ag_n_7": 0.0, "doc_n_7": 0.0, "days_since_event": np.nan})
    d = docs.dropna(subset=["date"]) if len(docs) else docs
    if len(d):
        d = d[~d["doc_type"].str.startswith(EXCLUS_DOCS)]
    if len(d):
        avail = (_dt(d["date"]).dt.normalize() + pd.Timedelta(days=1)).to_numpy()
        out["doc_n_7"], _ = _window_stats(avail, np.zeros(len(avail)), s, 7)
        ag = d["doc_type"].isin(AG_TYPES).to_numpy()
        if ag.any():
            out["ag_n_7"], _ = _window_stats(avail[ag], np.zeros(ag.sum()), s, 7)
        da = np.sort(avail)
        idx = np.searchsorted(da, s, side="right") - 1
        out["days_since_event"] = np.where(idx >= 0, (s - da[np.clip(idx, 0, None)]) / np.timedelta64(1, "D"), np.nan)
    return out
