"""Où y a-t-il du texte exploitable ? Couverture par année des articles et documents (avec leur lien à un titre).

Le texte intégral n'est jamais rapatrié : la longueur est calculée côté base, et chaque requête
utilise sa propre session courte (le pooler Supabase coupe les connexions longues).
"""
from __future__ import annotations

import time

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.models import Document, NewsArticle


def _query(session_factory, stmt, columns, tries: int = 4) -> pd.DataFrame:
    for i in range(tries):
        try:
            with session_factory() as db:
                rows = db.execute(stmt).all()
            return pd.DataFrame(rows, columns=columns)
        except DBAPIError:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
    raise RuntimeError("inatteignable")


def coverage_tables(session_factory) -> dict[str, pd.DataFrame]:
    arts = _query(session_factory,
                  select(NewsArticle.source, NewsArticle.published_at, NewsArticle.ticker),
                  ["source", "date", "ticker"])
    docs = _query(session_factory,
                  select(Document.source, Document.doc_type, Document.published_at, Document.ticker,
                         func.coalesce(func.length(Document.text), 0)),
                  ["source", "doc_type", "date", "ticker", "longueur"])
    out: dict[str, pd.DataFrame] = {}
    arts["annee"] = pd.to_datetime(arts["date"]).dt.year.fillna(0).astype(int)
    arts["lie"] = arts["ticker"].notna()
    out["articles"] = arts.groupby("annee").agg(articles=("source", "size"), lies_a_un_titre=("lie", "sum"))
    docs["annee"] = pd.to_datetime(docs["date"]).dt.year.fillna(0).astype(int)
    docs["lie"] = docs["ticker"].notna()
    docs["avec_texte"] = docs["longueur"] > 200
    out["documents"] = docs.groupby("annee").agg(documents=("source", "size"), avec_texte=("avec_texte", "sum"),
                                                 lies_a_un_titre=("lie", "sum"))
    out["documents_par_type"] = docs.pivot_table(index="annee", columns="doc_type", values="source",
                                                 aggfunc="size", fill_value=0)
    return out
