"""Supervision : les données du jour sont-elles arrivées ? (lecture seule, sessions courtes avec reprise)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import func, select

from app.models import CollectionRun, MacroObservation, MarketPrice, NewsArticle
from app.pipeline.coverage import _query


def collection_health(session_factory, today: date | None = None, days: int = 10) -> dict:
    today = today or date.today()
    since = today - timedelta(days=days)
    prices = _query(session_factory,
                    select(MarketPrice.session_date, func.count()).where(MarketPrice.session_date >= since)
                    .group_by(MarketPrice.session_date), ["jour", "lignes"])
    prices["jour"] = pd.to_datetime(prices["jour"]).dt.date
    got = dict(zip(prices["jour"], prices["lignes"]))
    cal = []
    for i in range(days, -1, -1):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        cal.append({"jour": d, "lignes": int(got.get(d, 0))})
    last_price = _query(session_factory, select(func.max(MarketPrice.session_date)), ["d"])["d"].iloc[0]
    runs = _query(session_factory,
                  select(CollectionRun.step, CollectionRun.started_at, CollectionRun.status, CollectionRun.n_items)
                  .order_by(CollectionRun.started_at.desc()).limit(80), ["etape", "debut", "etat", "n"])
    last_runs = runs.drop_duplicates("etape").sort_values("etape")
    news_last = _query(session_factory, select(func.max(NewsArticle.published_at)), ["d"])["d"].iloc[0]
    macro_last = _query(session_factory, select(func.max(MacroObservation.obs_date)), ["d"])["d"].iloc[0]
    return {"calendrier": pd.DataFrame(cal), "dernier_cours": last_price, "dernieres_executions": last_runs,
            "derniere_actualite": news_last, "derniere_macro": macro_last}


def missing_sessions(calendar: pd.DataFrame, today: date | None = None) -> list[date]:
    """Jours ouvrés passés sans aucun cours (un jour férié en fait partie : à confirmer, pas une erreur certaine)."""
    today = today or date.today()
    return [r.jour for r in calendar.itertuples() if r.lignes == 0 and r.jour < today]
