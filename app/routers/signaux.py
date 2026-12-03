"""Alertes de retournement et synthèse d'analyse par entreprise.

Tout est descriptif et chiffré : aucun conseil d'achat ou de vente. Chaque signal porte son bilan historique (voir app/ml/signaux.py) et un
signal dont l'efficacité n'est pas démontrée est affiché comme tel.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, not_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.features.alternative import EXCLUS_DOCS
from app.ml.signaux import HORIZON, SIGNAUX, indicateurs, signaux_titre, tendance, verdict, verdict_groupe
from app.models import Document, Instrument, MarketPrice, ModelRun
from app.nlp.names import full_name
from app.nlp.sectors import sector_of
from app.pipeline.adjust import load_adjusted_history
from app.routers.fundamentals import fundamentals_overview
from app.routers.stocks import get_instrument_or_404

router = APIRouter(tags=["Alertes et synthèse"])
MIN_SEANCES = 260
_CACHE: dict = {}

AVERTISSEMENT = ("Information indicative produite à partir de règles chiffrées et de l'historique : ce n'est ni une prévision ni un conseil d'investissement. "
                 "Un signal « non démontré » n'a pas fait mieux que le hasard dans le passé ; les tests portent sur des occurrences espacées d'au moins 10 séances "
                 "et restent indicatifs (plusieurs signaux testés, titres souvent corrélés).")


def _univers(db: Session) -> dict:
    """Calcule une fois par dernière séance les signaux de chaque action et les bilans groupés. Retourne {ticker: {...}} et le bilan par signal."""
    last_day = db.scalar(select(func.max(MarketPrice.session_date)))
    nb = db.scalar(select(func.count()).select_from(MarketPrice))
    cle = (last_day, nb)
    if _CACHE.get("cle") == cle:
        return _CACHE["val"]
    titres, parts = {}, {s.id: [] for s in SIGNAUX}
    for inst in db.scalars(select(Instrument).where(Instrument.instrument_type == "action")):
        h = load_adjusted_history(db, inst.ticker)
        h = h[h["close"] > 0].reset_index(drop=True)
        if len(h) < MIN_SEANCES:
            continue
        sig, ind = signaux_titre(h["close"])
        dates = pd.to_datetime(h["session_date"]).dt.date
        titres[inst.ticker] = {"inst": inst, "h": h, "dates": dates, "sig": sig, "ind": ind}
        for sid, v in sig.items():
            parts[sid].append(v["comptes"])
    bilan = {sid: verdict_groupe(p) for sid, p in parts.items()}
    val = {"titres": titres, "bilan": bilan}
    _CACHE.clear()
    _CACHE.update({"cle": cle, "val": val})
    return val


def _signaux_recents(t: dict, fenetre: int) -> list[dict]:
    out = []
    n = len(t["h"])
    for s in SIGNAUX:
        evt = t["sig"][s.id]["evt"].to_numpy()
        pos = np.flatnonzero(evt[-fenetre:])
        if not len(pos):
            continue
        i = n - fenetre + int(pos[-1])
        c = t["sig"][s.id]["comptes"]
        out.append({"id": s.id, "sens": s.sens, "libelle": s.libelle, "date": t["dates"].iloc[i].isoformat(), "il_y_a": n - 1 - i,
                    "stats_titre": verdict(c["n"], c["k"], c["base"]) | {"rend_median": None if c["rend_median"] is None else round(c["rend_median"], 4)}})
    return out


@router.get("/signaux")
def signaux(fenetre: int = Query(5, ge=1, le=20, description="signaux survenus durant les N dernières séances"), db: Session = Depends(get_db)):
    """Signaux de retournement récents de toutes les actions, chacun avec le bilan historique du signal (marché entier) et du titre seul."""
    u = _univers(db)
    items = []
    for ticker, t in u["titres"].items():
        sg = _signaux_recents(t, fenetre)
        if not sg:
            continue
        for s in sg:
            s["stats_marche"] = u["bilan"][s["id"]]
        close = t["h"]["close"]
        items.append({"ticker": ticker, "nom": full_name(t["inst"].code, t["inst"].name), "secteur": sector_of(t["inst"].code), "cours": float(close.iloc[-1]),
                      "variation_1j": float((close.iloc[-1] / close.iloc[-2] - 1) * 100) if len(close) > 1 else None,
                      "tendance": tendance(t["ind"])["etat"], "signaux": sorted(sg, key=lambda s: s["il_y_a"]),
                      "nb_haussiers": sum(s["sens"] == "haussier" for s in sg), "nb_baissiers": sum(s["sens"] == "baissier" for s in sg)})
    items.sort(key=lambda x: (-(x["nb_haussiers"] + x["nb_baissiers"]), x["ticker"]))
    bilan = [{"id": s.id, "sens": s.sens, "libelle": s.libelle} | u["bilan"][s.id] for s in SIGNAUX]
    derniere = max((t["dates"].iloc[-1] for t in u["titres"].values()), default=None)
    return {"date": derniere.isoformat() if derniere else None, "fenetre": fenetre, "horizon": HORIZON, "nb_titres_analyses": len(u["titres"]),
            "items": items, "bilan": bilan, "avertissement": AVERTISSEMENT}


def _perf(close: pd.Series, dates: pd.Series, jours: int) -> float | None:
    ref = close[pd.to_datetime(dates) <= pd.Timestamp(dates.iloc[-1]) - pd.Timedelta(days=jours)]
    return None if ref.empty else round(float(close.iloc[-1] / ref.iloc[-1] - 1) * 100, 1)


def _point(niveau: str, texte: str) -> dict:
    return {"niveau": niveau, "texte": texte}   # niveau : positif | attention | info


@router.get("/analyse/{ticker}")
def analyse(ticker: str, db: Session = Depends(get_db)):
    """Synthèse chiffrée d'une entreprise : tendance, élan, signaux de retournement, valorisation, liquidité, publications, fiabilité du modèle."""
    inst = get_instrument_or_404(db, ticker)
    h = load_adjusted_history(db, inst.ticker)
    h = h[h["close"] > 0].reset_index(drop=True)
    if len(h) < 60:
        return {"ticker": inst.ticker, "disponible": False, "raison": f"Historique trop court ({len(h)} séances)."}
    close, dates = h["close"], pd.to_datetime(h["session_date"]).dt.date
    ind = indicateurs(close)
    tend = tendance(ind)
    rsi, macd_h = float(ind["rsi"].iloc[-1]) if not np.isnan(ind["rsi"].iloc[-1]) else None, float(ind["macd"].iloc[-1] - ind["macd_sig"].iloc[-1]) if not np.isnan(ind["macd_sig"].iloc[-1]) else None
    an = close.iloc[-252:] if len(close) >= 252 else close
    r = np.diff(np.log(close.to_numpy()))
    vol60 = float(np.std(r[-60:], ddof=1) * np.sqrt(252) * 100) if len(r) >= 60 else None
    u = _univers(db)
    vol_ref = float(np.median([np.std(np.diff(np.log(x["h"]["close"].to_numpy()))[-60:], ddof=1) * np.sqrt(252) * 100 for x in u["titres"].values()])) if u["titres"] else None
    sans_echange = None
    vols = h["volume"].tail(60)
    if len(vols):
        sans_echange = round(float((vols.fillna(0) == 0).mean() * 100), 0)
    t = u["titres"].get(inst.ticker)
    sg = _signaux_recents(t, 10) if t else []
    for s in sg:
        s["stats_marche"] = u["bilan"][s["id"]]

    funds = {f.ticker: f for f in fundamentals_overview(db)}
    f = funds.get(inst.ticker)

    def med(attr):
        xs = [getattr(x, attr) for x in funds.values() if getattr(x, attr) is not None]
        return float(np.median(xs)) if len(xs) >= 5 else None
    fond = None if f is None else {"exercice": f.year, "per": f.per, "per_median": med("per"), "rendement": f.dividend_yield, "rendement_median": med("dividend_yield"),
                                   "roe": f.roe, "roe_median": med("roe"), "payout": f.payout, "croissance_ca": f.revenue_growth,
                                   "croissance_resultat": f.net_income_growth, "marge_nette": f.net_margin, "dette_cp": f.debt_to_equity}
    since = datetime.combine(dates.iloc[-1], datetime.min.time()) - timedelta(days=30)
    docs = [{"date": d.published_at.date().isoformat(), "titre": d.title, "type": d.doc_type, "url": d.url} for d in db.scalars(
        select(Document).where(Document.ticker == inst.ticker, Document.published_at >= since, *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS])
        .order_by(Document.published_at.desc()).limit(6))]
    run = db.scalar(select(ModelRun).where(ModelRun.ticker == inst.ticker, ModelRun.horizon == 5).order_by(ModelRun.created_at.desc()))
    modele = None if run is None else {"nom": run.model_name, "skill": run.skill_vs_naive, "bat_le_naif": bool(run.skill_vs_naive and run.skill_vs_naive > 0)}

    prix = {"cours": float(close.iloc[-1]), "date": dates.iloc[-1].isoformat(), "variation_1j": round(float((close.iloc[-1] / close.iloc[-2] - 1) * 100), 2),
            "perf_1m": _perf(close, dates, 31), "perf_3m": _perf(close, dates, 92), "perf_6m": _perf(close, dates, 183), "perf_1a": _perf(close, dates, 365),
            "plus_haut_52s": float(an.max()), "plus_bas_52s": float(an.min()),
            "ecart_plus_haut_pct": round(float((close.iloc[-1] / an.max() - 1) * 100), 1), "ecart_plus_bas_pct": round(float((close.iloc[-1] / an.min() - 1) * 100), 1)}

    pts = []
    if tend["etat"] == "haussière":
        pts.append(_point("positif", f"Tendance haussière : cours {tend['ecart_mm200_pct']:+.1f} % au-dessus de sa moyenne 200 jours, moyenne 50 j au-dessus de la 200 j."))
    elif tend["etat"] == "baissière":
        pts.append(_point("attention", f"Tendance baissière : cours {tend['ecart_mm200_pct']:+.1f} % par rapport à sa moyenne 200 jours, moyenne 50 j sous la 200 j."))
    elif tend["etat"] == "mixte":
        pts.append(_point("info", f"Tendance mixte : cours {tend['ecart_mm200_pct']:+.1f} % par rapport à sa moyenne 200 jours, signaux contradictoires entre moyennes 50 j et 200 j."))
    if rsi is not None:
        if rsi < 30:
            pts.append(_point("info", f"RSI à {rsi:.0f} : zone de survente (le titre a beaucoup baissé récemment)."))
        elif rsi > 70:
            pts.append(_point("attention", f"RSI à {rsi:.0f} : zone de surachat (le titre a beaucoup monté récemment)."))
    if prix["ecart_plus_haut_pct"] > -3:
        pts.append(_point("info", f"Cours proche de son plus haut sur 52 semaines ({prix['ecart_plus_haut_pct']:+.1f} %)."))
    elif prix["ecart_plus_bas_pct"] < 5:
        pts.append(_point("attention", f"Cours proche de son plus bas sur 52 semaines ({prix['ecart_plus_bas_pct']:+.1f} % au-dessus)."))
    for s in sg:
        m = s["stats_marche"]
        preuve = {"significatif": f"historiquement suivi dans le sens annoncé {round(100 * m['taux'])} % du temps à {HORIZON} séances (contre {round(100 * m['base'])} % au hasard, {m['n']} cas)" if m.get("taux") is not None else "",
                  "non démontré": "son efficacité n'est pas démontrée sur l'historique de la BRVM", "contraire": "historiquement, le marché a plutôt fait l'inverse après ce signal",
                  "insuffisant": "trop peu de cas passés pour juger"}[m["niveau"]]
        pts.append(_point("positif" if s["sens"] == "haussier" and m["niveau"] == "significatif" else "attention" if s["sens"] == "baissier" and m["niveau"] == "significatif" else "info",
                          f"Signal {s['sens']} il y a {s['il_y_a']} séance(s) : {s['libelle']} ; {preuve}."))
    if fond:
        if fond["per"] is not None and fond["per_median"]:
            rel = fond["per"] / fond["per_median"]
            pts.append(_point("positif" if rel < 0.7 else "attention" if rel > 1.4 else "info", f"PER de {fond['per']:.1f} contre {fond['per_median']:.1f} pour la médiane des sociétés cotées."))
        if fond["rendement"] is not None and fond["rendement_median"]:
            pts.append(_point("positif" if fond["rendement"] > 1.3 * fond["rendement_median"] else "info", f"Rendement du dernier dividende : {fond['rendement']:.1f} % (médiane {fond['rendement_median']:.1f} %)."))
        if fond["payout"] is not None and fond["payout"] > 100:
            pts.append(_point("attention", f"Dividende supérieur au bénéfice par action (taux de distribution {fond['payout']:.0f} %) : difficilement tenable dans la durée."))
        if fond["croissance_resultat"] is not None:
            pts.append(_point("positif" if fond["croissance_resultat"] > 10 else "attention" if fond["croissance_resultat"] < -10 else "info", f"Résultat net {fond['croissance_resultat']:+.0f} % sur le dernier exercice ({fond['exercice']})."))
        if fond["dette_cp"] is not None and fond["dette_cp"] > 2:
            pts.append(_point("attention", f"Dette financière élevée : {fond['dette_cp']:.1f} fois les capitaux propres."))
    else:
        pts.append(_point("info", "Pas de chiffres financiers en base pour cette société : valorisation non évaluée."))
    if sans_echange is not None and sans_echange >= 40:
        pts.append(_point("attention", f"Titre peu liquide : aucun échange sur {sans_echange:.0f} % des 60 dernières séances. Acheter ou vendre en quantité peut faire bouger le cours."))
    if vol60 is not None and vol_ref and vol60 > 1.5 * vol_ref:
        pts.append(_point("attention", f"Volatilité élevée : {vol60:.0f} % par an, contre {vol_ref:.0f} % pour la médiane des actions."))
    if docs:
        pts.append(_point("info", f"{len(docs)} publication(s) de la société ces 30 jours : les variations qui suivent sont en moyenne ~20 % plus amples."))
    if modele and not modele["bat_le_naif"]:
        pts.append(_point("info", "Le modèle de prévision de ce titre ne fait pas mieux que « le cours ne bouge pas » : ne pas s'appuyer sur sa valeur centrale."))
    ordre = {"attention": 0, "positif": 1, "info": 2}
    pts.sort(key=lambda p: ordre[p["niveau"]])
    return {"ticker": inst.ticker, "disponible": True, "nom": full_name(inst.code, inst.name), "secteur": sector_of(inst.code), "prix": prix,
            "tendance": tend, "elan": {"rsi": None if rsi is None else round(rsi, 1), "macd_hist": None if macd_h is None else round(macd_h, 3)},
            "volatilite": {"annuelle_60j": None if vol60 is None else round(vol60, 1), "mediane_marche": None if vol_ref is None else round(vol_ref, 1)},
            "liquidite": {"seances_sans_echange_pct": sans_echange, "volume_median_60j": float(vols.median()) if len(vols) else None},
            "signaux": sg, "fondamentaux": fond, "publications": docs, "modele": modele, "points": pts, "avertissement": AVERTISSEMENT}
