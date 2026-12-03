"""Charge depuis la base les événements texte et séries macro d'un titre (voir alternative.py)."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, MacroObservation, NewsArticle, TextMention


def load_events(db: Session, ticker: str) -> pd.DataFrame:
    """Articles et documents dont ce titre est le sujet principal : date, kind, sentiment."""
    art = db.execute(select(NewsArticle.published_at, NewsArticle.sentiment)
                     .join(TextMention, (TextMention.ref_id == NewsArticle.id) & (TextMention.kind == "article"))
                     .where(TextMention.ticker == ticker, TextMention.is_main.is_(True))).all()
    doc = db.execute(select(Document.published_at)
                     .join(TextMention, (TextMention.ref_id == Document.id) & (TextMention.kind == "document"))
                     .where(TextMention.ticker == ticker, TextMention.is_main.is_(True))).all()
    db.commit()
    rows = [(d, "article", s if s is not None else 0.0) for d, s in art] + [(d, "document", 0.0) for (d,) in doc]
    return pd.DataFrame(rows, columns=["date", "kind", "sentiment"])


def load_market_news(db: Session) -> pd.DataFrame:
    """Articles dont le titre parle de la BRVM (ambiance de marché, commune à tous les titres)."""
    rows = db.execute(select(NewsArticle.published_at, NewsArticle.sentiment)
                      .where(NewsArticle.title.ilike("%brvm%"))).all()
    db.commit()
    return pd.DataFrame([(d, s if s is not None else 0.0) for d, s in rows], columns=["date", "sentiment"])


def load_macro(db: Session) -> pd.DataFrame:
    rows = db.execute(select(MacroObservation.series, MacroObservation.obs_date, MacroObservation.value)).all()
    db.commit()
    return pd.DataFrame(rows, columns=["series", "obs_date", "value"])


def load_company_docs(db: Session, ticker: str) -> pd.DataFrame:
    """Documents rattachés à ce titre (même sélection que l'étude d'événements) : date, doc_type."""
    rows = db.execute(select(Document.published_at, Document.doc_type)
                      .where(Document.ticker == ticker, Document.published_at.is_not(None))).all()
    db.commit()
    return pd.DataFrame(rows, columns=["date", "doc_type"])


def load_market_docs(db: Session) -> pd.DataFrame:
    """Tous les documents datés, liés ou non à un titre (pour un indice : le marché entier) : date, doc_type."""
    rows = db.execute(select(Document.published_at, Document.doc_type).where(Document.published_at.is_not(None))).all()
    db.commit()
    return pd.DataFrame(rows, columns=["date", "doc_type"])
