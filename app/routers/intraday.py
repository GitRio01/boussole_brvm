"""Cours en cours de séance : évolution du jour pour un titre, et dernier instantané de tous les titres."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.collectors.live import derniere_seance, est_perime
from app.models import Instrument, IntradayQuote
from app.routers.stocks import get_instrument_or_404

router = APIRouter(tags=["Cours en séance"])


def _jour(db: Session, instrument_id: int | None = None):
    q = select(func.max(IntradayQuote.quoted_at))
    if instrument_id is not None:
        q = q.where(IntradayQuote.instrument_id == instrument_id)
    ts = db.scalar(q)
    return None if ts is None else ts.date()


_cache: dict = {}


def _veilles(db: Session, jour) -> dict:
    """Dernière séance antérieure de chaque titre, gardée 60 s en mémoire (toutes les pages la demandent toutes les 30 s)."""
    c = _cache.get(jour)
    if c is None or time.time() - c[0] > 60:
        c = _cache[jour] = (time.time(), derniere_seance(db, jour))
    return c[1]


@router.get("/stocks/{ticker}/intraday")
def intraday(ticker: str, db: Session = Depends(get_db)):
    """Évolution du cours pendant la dernière séance enregistrée pour ce titre (liste vide si aucune)."""
    inst = get_instrument_or_404(db, ticker)
    try:
        jour = _jour(db, inst.id)
        if jour is None:
            return {"ticker": inst.ticker, "date": None, "points": []}
        debut = datetime.combine(jour, datetime.min.time())
        rows = db.execute(select(IntradayQuote.quoted_at, IntradayQuote.last, IntradayQuote.volume, IntradayQuote.variation,
                                 IntradayQuote.open, IntradayQuote.high, IntradayQuote.low)
                          .where(IntradayQuote.instrument_id == inst.id, IntradayQuote.quoted_at >= debut,
                                 IntradayQuote.quoted_at < debut + timedelta(days=1)).order_by(IntradayQuote.quoted_at)).all()
    except SQLAlchemyError:  # table absente : python -m scripts.init_db
        db.rollback()
        return {"ticker": inst.ticker, "date": None, "points": []}
    veille = derniere_seance(db, jour).get(inst.id)
    pts = [{"t": t.isoformat(), "last": c, "volume": v, "variation": var} for t, c, v, var, o, h, lo in rows
           if not est_perime(c, o, h, lo, v, var, veille)]
    return {"ticker": inst.ticker, "date": jour.isoformat() if pts else None, "points": pts}


@router.get("/live")
def live(db: Session = Depends(get_db)):
    """Dernier instantané de chaque action pour la dernière séance en cours ou terminée ({date, quotes: {ticker: {...}}})."""
    try:
        jour = _jour(db)
        if jour is None:
            return {"date": None, "quotes": {}}
        debut = datetime.combine(jour, datetime.min.time())
        last_ts = (select(IntradayQuote.instrument_id, func.max(IntradayQuote.quoted_at).label("ts"))
                   .where(IntradayQuote.quoted_at >= debut).group_by(IntradayQuote.instrument_id).subquery())
        rows = db.execute(select(Instrument.ticker, Instrument.id, IntradayQuote.last, IntradayQuote.open, IntradayQuote.high, IntradayQuote.low,
                                 IntradayQuote.volume, IntradayQuote.variation, IntradayQuote.quoted_at)
                          .join(IntradayQuote, IntradayQuote.instrument_id == Instrument.id)
                          .join(last_ts, (last_ts.c.instrument_id == IntradayQuote.instrument_id) & (last_ts.c.ts == IntradayQuote.quoted_at))).all()
    except SQLAlchemyError:
        db.rollback()
        return {"date": None, "quotes": {}}
    # un titre qui n'a pas encore coté aujourd'hui n'apparaît pas (Sika réaffiche alors la séance d'hier)
    veilles = _veilles(db, jour)
    maintenant = datetime.utcnow()
    en_cours = jour == maintenant.date() and maintenant.weekday() < 5 and (8, 55) <= (maintenant.hour, maintenant.minute) < (15, 40)
    # en_cours : tant que la séance dure, le direct prime sur la ligne du jour de la base ; ensuite la base (confirmée à 17 h) fait foi
    return {"date": jour.isoformat(), "en_cours": en_cours,
            "quotes": {t: {"last": c, "open": o, "high": h, "low": lo, "volume": v, "variation": var, "at": at.isoformat()}
                       for t, i, c, o, h, lo, v, var, at in rows if not est_perime(c, o, h, lo, v, var, veilles.get(i))}}
