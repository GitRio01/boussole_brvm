"""Endpoints actualités."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import NewsArticle
from app.schemas import NewsOut

router = APIRouter(tags=["Actualités"])


@router.get("/news", response_model=list[NewsOut])
def latest_news(limit: int = Query(20, ge=1, le=200), q: str | None = Query(None, description="mot dans le titre"),
                db: Session = Depends(get_db)):
    """Dernières actualités (toutes entreprises), avec score de sentiment."""
    stmt = select(NewsArticle).order_by(desc(NewsArticle.published_at)).limit(limit)
    if q:
        stmt = stmt.where(NewsArticle.title.ilike(f"%{q}%"))
    return db.scalars(stmt).all()


@router.get("/news/{ticker}", response_model=list[NewsOut])
def ticker_news(ticker: str, limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """Actualités associées à un titre.

    NB : l'association article -> titre sera alimentée à l'étape 4 ; tant qu'elle ne l'est pas,
    la liste est vide. Utiliser /news en attendant.
    """
    return db.scalars(select(NewsArticle).where(NewsArticle.ticker == ticker.strip().upper())
                      .order_by(desc(NewsArticle.published_at)).limit(limit)).all()
