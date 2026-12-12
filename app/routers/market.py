"""Vue d'ensemble du marché (écran « Marché ») et repères d'événements pour le graphique d'un titre."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, not_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.features.alternative import EXCLUS_DOCS
from app.ml.canal import zone_canal
from app.ml.predict import RECENT_DAYS, WIDEN_AFTER_DOCUMENT
from app.models import CorporateAction, Document, FinancialStatement, Instrument, MarketPrice
from app.pipeline.adjust import adjust_for_splits
from app.routers.stocks import get_instrument_or_404
from app.schemas import EventOut, MarketRow

router = APIRouter(tags=["Marché"])
Z90 = 1.645
DIVIDENDE = re.compile(r"dividende", re.IGNORECASE)
AG_TYPES = ("convocations_ag", "projets_resolution")


def _daily_vol(closes: np.ndarray, n: int) -> float | None:
    r = np.diff(np.log(closes[closes > 0]))[-n:]
    return float(np.std(r, ddof=1) * 100) if len(r) >= max(10, n // 2) else None


_ZONES: dict = {}
MIN_SEANCES_CANAL = 750          # même minimum que la page Canal d'un titre : sinon la droite n'est pas fiable


@router.get("/market/canal")
def market_canal(db: Session = Depends(get_db)):
    """Zone de chaque action dans son canal de régression (z en σ, retour depuis ±2σ) : une seule requête pour tout le marché.
    Calculé une fois par état de la base ; le front recalcule z avec le cours en direct grâce à `droite` et `sigma`."""
    last_day = db.scalar(select(func.max(MarketPrice.session_date)))
    if last_day is None:
        return []
    cle = (last_day, db.scalar(select(func.count()).select_from(MarketPrice)))
    if _ZONES.get("cle") == cle:
        return _ZONES["data"]
    rows = db.execute(select(Instrument.ticker, Instrument.id, MarketPrice.session_date, MarketPrice.close)
                      .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                      .where(Instrument.instrument_type == "action", MarketPrice.close > 0)
                      .order_by(Instrument.ticker, MarketPrice.session_date)).all()
    frame = pd.DataFrame(rows, columns=["ticker", "iid", "session_date", "close"])
    actions: dict[int, list] = {}
    for a in db.scalars(select(CorporateAction).where(CorporateAction.kind == "split")):
        actions.setdefault(a.instrument_id, []).append((a.action_date, a.ratio))
    out = []
    for ticker, g in frame.groupby("ticker"):
        if len(g) < MIN_SEANCES_CANAL:
            continue
        g = adjust_for_splits(g.reset_index(drop=True), actions.get(int(g["iid"].iloc[0]), []))
        res = zone_canal(g["session_date"], g["close"].to_numpy(dtype=float))
        if res:
            out.append({"ticker": ticker, **res})
    _ZONES["cle"], _ZONES["data"] = cle, out
    return out


@router.get("/market", response_model=list[MarketRow])
def market(lookback_days: int = Query(200, ge=60, le=800), db: Session = Depends(get_db)):
    """Une ligne par instrument : volatilité récente, amplitude attendue à 5 séances et état de la marge
    (élargie de 20 % si la société a publié un document ces 7 derniers jours). Trois requêtes en tout."""
    last_day = db.scalar(select(func.max(MarketPrice.session_date)))
    if last_day is None:
        return []
    since = last_day - timedelta(days=lookback_days)
    rows = db.execute(select(Instrument.ticker, Instrument.id, Instrument.instrument_type, MarketPrice.session_date,
                             MarketPrice.close, MarketPrice.variation, MarketPrice.low, MarketPrice.high, MarketPrice.open)
                      .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                      .where(MarketPrice.session_date >= since).order_by(Instrument.ticker, MarketPrice.session_date)).all()
    frame = pd.DataFrame(rows, columns=["ticker", "iid", "type", "session_date", "close", "variation", "low", "high", "open"])
    frame[["low", "high", "open"]] = frame[["low", "high", "open"]].apply(pd.to_numeric, errors="coerce")   # colonnes vides (None) -> NaN : l'ajustement divise
    actions: dict[int, list] = {}
    for a in db.scalars(select(CorporateAction).where(CorporateAction.kind == "split")):
        actions.setdefault(a.instrument_id, []).append((a.action_date, a.ratio))
    doc_since = datetime.combine(last_day, datetime.min.time()) - timedelta(days=RECENT_DAYS)
    docs = dict(db.execute(select(Document.ticker, func.count()).where(
        Document.ticker.is_not(None), Document.published_at >= doc_since,
        *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS]).group_by(Document.ticker)).all())

    out: list[MarketRow] = []
    for ticker, g in frame.groupby("ticker"):
        g = adjust_for_splits(g.reset_index(drop=True), actions.get(int(g["iid"].iloc[0]), []))
        closes = g["close"].to_numpy(dtype=float)
        if len(closes) < 30:
            continue
        v20, v60 = _daily_vol(closes, 20), _daily_vol(closes, 60)
        n_docs = int(docs.get(ticker, 0))
        rng = Z90 * v60 * np.sqrt(5) if v60 is not None else None
        nz = lambda x: None if pd.isna(x) else float(x)
        var_base = None if pd.isna(g["variation"].iloc[-1]) else float(g["variation"].iloc[-1])
        var = var_base if var_base is not None else (round(float(closes[-1] / closes[-2] - 1) * 100, 2) if closes[-2] else None)
        # veille affichée = celle qui donne la variation de la bourse : la série est ajustée des dividendes, et le jour d'un détachement
        # la clôture « brute » du jour ne se compare pas à la veille ajustée (SHEC.CI : 1 762,37 en base pour 1 850 coté)
        veille = float(closes[-1]) / (1 + var_base / 100) if var_base is not None and var_base > -100 else float(closes[-2])
        out.append(MarketRow(
            ticker=ticker, instrument_type=str(g["type"].iloc[0]), last_date=pd.Timestamp(g["session_date"].iloc[-1]).date(),
            last_close=float(closes[-1]), variation=var,
            # cours de veille = clôture précédente DU TITRE (ajustée des fractionnements, comme la clôture) ; bas / haut = extrêmes de la dernière séance
            previous_close=round(veille, 2), previous_date=pd.Timestamp(g["session_date"].iloc[-2]).date(),
            open=nz(g["open"].iloc[-1]), low=nz(g["low"].iloc[-1]), high=nz(g["high"].iloc[-1]),
            vol_20=v20, vol_60=v60, range_5=rng,
            range_5_adjusted=None if rng is None else rng * (WIDEN_AFTER_DOCUMENT if n_docs else 1.0),
            recent_documents=n_docs, interval_widened=bool(n_docs)))
    return sorted(out, key=lambda r: -(r.range_5_adjusted or 0))


@router.get("/market/resume")
def market_resume(db: Session = Depends(get_db)):
    """Page « Résumé » du marché, à la manière de la BRVM : indices, valeur des transactions, capitalisation et classements de la dernière séance.
    La valeur des transactions est ESTIMÉE (volume × cours de clôture, hors opérations de blocs) ; la capitalisation l'est aussi
    (cours × nombre de titres déduit de résultat net / BNPA) et ne couvre que les sociétés dont les chiffres sont en base."""
    last_day = db.scalar(select(func.max(MarketPrice.session_date)))
    if last_day is None:
        return {"date": None, "valeur_transactions": None, "capitalisation_actions": None, "indices": [], "indices_arretes": [], "titres": []}
    prev_day = db.scalar(select(func.max(MarketPrice.session_date)).where(MarketPrice.session_date < last_day))
    rows = db.execute(select(Instrument.ticker, Instrument.code, Instrument.name, Instrument.instrument_type, MarketPrice.close, MarketPrice.variation,
                             MarketPrice.volume, MarketPrice.session_date)
                      .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                      .where(MarketPrice.session_date == last_day, Instrument.instrument_type.in_(("action", "indice")))).all()
    prev = dict(db.execute(select(Instrument.ticker, MarketPrice.close).join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                           .where(MarketPrice.session_date == prev_day)).all()) if prev_day else {}
    shares: dict[str, float] = {}
    latest: dict[str, FinancialStatement] = {}
    for r in db.scalars(select(FinancialStatement).where(FinancialStatement.net_income.is_not(None), FinancialStatement.eps.is_not(None))):
        if r.eps and r.net_income and r.eps > 0 and r.net_income > 0 and (r.ticker not in latest or r.year > latest[r.ticker].year):
            latest[r.ticker] = r
    for t, r in latest.items():
        shares[t] = r.net_income * 1e6 / r.eps

    def variation(t, close, var):
        if prev.get(t):
            return round((close / prev[t] - 1) * 100, 2)
        return None if var is None else float(var)

    titres, indices = [], []
    for t, code, name, typ, close, var, vol, d in rows:
        v = variation(t, float(close), var)
        if typ == "indice":
            indices.append({"ticker": t, "code": code, "nom": name, "valeur": float(close), "variation": v})
            continue
        cap = float(close) * shares[t] if t in shares else None
        titres.append({"ticker": t, "code": code, "nom": name, "cours": float(close), "variation": v, "volume": int(vol or 0),
                       "valeur": float(close) * int(vol or 0), "capitalisation": cap})
    cap_totale = sum(x["capitalisation"] for x in titres if x["capitalisation"])
    ordre = {"BRVMC": 0, "BRVM30": 1, "BRVMPR": 2}
    indices.sort(key=lambda i: (ordre.get(i["ticker"], 9), i["ticker"]))
    # Indices sans séance à la dernière date (anciens indices sectoriels arrêtés fin 2025...) : dernière valeur connue, présentés à part.
    actifs = {i["ticker"] for i in indices}
    dern = (select(MarketPrice.instrument_id, func.max(MarketPrice.session_date).label("d")).group_by(MarketPrice.instrument_id).subquery())
    arretes = [{"ticker": t, "code": code, "nom": name, "valeur": float(close), "variation": None, "derniere_seance": d.isoformat()}
               for t, code, name, close, d in db.execute(
                   select(Instrument.ticker, Instrument.code, Instrument.name, MarketPrice.close, MarketPrice.session_date)
                   .join(dern, dern.c.instrument_id == Instrument.id)
                   .join(MarketPrice, (MarketPrice.instrument_id == Instrument.id) & (MarketPrice.session_date == dern.c.d))
                   .where(Instrument.instrument_type == "indice").order_by(Instrument.ticker)).all() if t not in actifs]
    return {"date": last_day.isoformat(), "valeur_transactions": sum(x["valeur"] for x in titres),
            "capitalisation_actions": {"montant": cap_totale or None, "nb_societes": sum(1 for x in titres if x["capitalisation"]), "nb_total": len(titres)},
            "indices": indices, "indices_arretes": arretes, "titres": titres,
            "note": "Valeur des transactions estimée (volume × cours de clôture, sans les blocs). Capitalisation estimée d'après le nombre de titres déduit de "
                    "résultat net / BNPA, pour les sociétés dont les chiffres sont en base : elle est inférieure à la capitalisation officielle."}


@router.get("/events/{ticker}", response_model=list[EventOut])
def events(ticker: str, days: int = Query(400, ge=1, le=3000), db: Session = Depends(get_db)):
    """Repères pour le graphique : convocations d'AG, publications mentionnant un dividende, fractionnements,
    autres publications de la société (hors documents macro). Le montant des dividendes n'a pas de date de
    paiement en base : on repère donc les *avis* de dividende, pas les versements."""
    inst = get_instrument_or_404(db, ticker)
    since = datetime.now() - timedelta(days=days)
    out: list[EventOut] = []
    for d in db.scalars(select(Document).where(
            Document.ticker == inst.ticker, Document.published_at.is_not(None), Document.published_at >= since,
            *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS]).order_by(Document.published_at)):
        kind = "ag" if d.doc_type in AG_TYPES else "dividende" if DIVIDENDE.search(d.title or "") else "document"
        out.append(EventOut(date=d.published_at.date(), kind=kind, label=d.title, url=d.url))
    for a in db.scalars(select(CorporateAction).where(CorporateAction.instrument_id == inst.id,
                                                      CorporateAction.action_date >= since.date())):
        out.append(EventOut(date=a.action_date, kind="split", label=f"Fractionnement ×{a.ratio:g}", url=None))
    return sorted(out, key=lambda e: e.date)
