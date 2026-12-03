"""Endpoints cours : liste des titres et historique."""
from __future__ import annotations

from datetime import date

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CorporateAction, Instrument, MarketPrice
from app.pipeline.adjust import adjust_for_splits
from app.nlp.names import full_name
from app.schemas import PriceOut, StockOut

router = APIRouter(tags=["Actions"])
VALID_TYPES = {"action", "obligation", "indice"}


def get_instrument_or_404(db: Session, ticker: str) -> Instrument:
    """Recherche insensible à la casse (SNTS.sn, snts.SN... désignent le même titre)."""
    inst = db.scalar(select(Instrument).where(Instrument.ticker == ticker.strip().upper()))
    if not inst:
        raise HTTPException(404, f"Titre inconnu : {ticker}")
    return inst


@router.get("/stocks", response_model=list[StockOut])
def list_stocks(instrument_type: str | None = Query(None, description="action | obligation | indice"),
                db: Session = Depends(get_db)):
    """Liste des instruments avec leur dernier cours."""
    if instrument_type and instrument_type not in VALID_TYPES:
        raise HTTPException(422, "instrument_type doit être action, obligation ou indice.")
    # Dernière séance de chaque instrument, puis jointure pour récupérer le cours de ce jour.
    last = (select(MarketPrice.instrument_id, func.max(MarketPrice.session_date).label("d"),
                   func.count().label("n")).group_by(MarketPrice.instrument_id).subquery())
    q = (select(Instrument, MarketPrice, last.c.n)
         .join(last, last.c.instrument_id == Instrument.id)
         .join(MarketPrice, (MarketPrice.instrument_id == Instrument.id) & (MarketPrice.session_date == last.c.d))
         .order_by(Instrument.ticker))
    if instrument_type:
        q = q.where(Instrument.instrument_type == instrument_type)
    return [StockOut(ticker=i.ticker, code=i.code, name=full_name(i.code, i.name), country=i.country, instrument_type=i.instrument_type,
                     last_date=p.session_date, last_close=p.close, variation=p.variation, observations=n)
            for i, p, n in db.execute(q).all()]


@router.get("/stocks/{ticker}/history", response_model=list[PriceOut])
def history(ticker: str,
            limit: int = Query(250, ge=1, le=5000, description="nombre de séances les plus récentes"),
            start: date | None = None, end: date | None = None,
            adjusted: bool = Query(True, description="cours ajustés des fractionnements (unités actuelles)"),
            db: Session = Depends(get_db)):
    """Historique des cours, du plus ancien au plus récent (prêt pour un graphique)."""
    inst = get_instrument_or_404(db, ticker)
    q = select(MarketPrice).where(MarketPrice.instrument_id == inst.id)
    if start:
        q = q.where(MarketPrice.session_date >= start)
    if end:
        q = q.where(MarketPrice.session_date <= end)
    rows = list(reversed(db.scalars(q.order_by(MarketPrice.session_date.desc()).limit(limit)).all()))
    actions = [(a.action_date, a.ratio) for a in db.scalars(
        select(CorporateAction).where(CorporateAction.instrument_id == inst.id, CorporateAction.kind == "split"))]
    if not adjusted or not actions or not rows:
        return rows
    # Sans cet ajustement, un fractionnement 10 pour 1 (SNTS.SN, 26/10/2026) dessine une chute de 90 % sur le graphique.
    frame = adjust_for_splits(pd.DataFrame([{"session_date": r.session_date, "open": r.open, "high": r.high, "low": r.low,
                                             "close": r.close, "volume": r.volume, "variation": r.variation} for r in rows]), actions)
    return [PriceOut(session_date=pd.Timestamp(f.session_date).date(), open=_nn(f.open), high=_nn(f.high), low=_nn(f.low),
                     close=float(f.close), volume=int(f.volume), variation=_nn(f.variation)) for f in frame.itertuples()]


def _nn(v):
    return None if v is None or pd.isna(v) else float(v)
