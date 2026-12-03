"""Lectures statistiques descriptives d'un titre (onglet « Analyses ») : niveaux, zones et volatilité, saisonnalité, probabilités, PER."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.ml import analyse as A
from app.models import CorporateAction, FinancialStatement, MarketPrice
from app.pipeline.adjust import load_adjusted_history
from app.routers.stocks import get_instrument_or_404

router = APIRouter(tags=["Analyses"])


@router.get("/statistiques/{ticker}")
def statistiques_titre(ticker: str, db: Session = Depends(get_db)):
    inst = get_instrument_or_404(db, ticker)
    h = load_adjusted_history(db, inst.ticker)
    h = h[h["close"] > 0].reset_index(drop=True)
    if len(h) < A.MIN_SEANCES:
        raise HTTPException(422, f"Historique trop court ({len(h)} séances, minimum {A.MIN_SEANCES}).")
    dates, vals = h["session_date"], h["close"].to_numpy()
    out = {"ticker": inst.ticker, "seances": len(h), "niveaux": A.niveaux(dates, vals), "zones": A.zones_volatilite(dates, vals),
           "saison": A.saisonnalite(dates, vals), "probas": A.probabilites(dates, vals), "per": {"disponible": False, "raison": "Pas de BNPA collecté."}}
    eps = {r.year: r.eps for r in db.scalars(select(FinancialStatement).where(FinancialStatement.ticker == inst.ticker)) if r.eps}
    if eps:
        brut = [(d, c) for d, c in db.execute(select(MarketPrice.session_date, MarketPrice.close).where(MarketPrice.instrument_id == inst.id)
                                              .order_by(MarketPrice.session_date)).all() if c and c > 0]
        scissions = [a.action_date for a in db.scalars(select(CorporateAction).where(CorporateAction.instrument_id == inst.id, CorporateAction.kind == "split"))]
        out["per"] = A.valorisation_per([d for d, _ in brut], [c for _, c in brut], eps, max(scissions) if scissions else None)
        out["per"]["scission"] = str(max(scissions)) if scissions else None
    return out
