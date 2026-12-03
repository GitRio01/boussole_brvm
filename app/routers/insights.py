"""Alertes de publication et bilan honnête des modèles (alimentent l'interface React)."""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
from fastapi import APIRouter, Depends, Query
from sqlalchemy import not_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.features.alternative import EXCLUS_DOCS
from app.models import Document, ModelRun
from app.schemas import AlertOut, EvaluationItem, EvaluationOut

router = APIRouter(tags=["Analyses"])

NOTE = ("« skill » > 0 : le modèle bat « le cours ne bouge pas » hors échantillon. Tests menés à 5 séances : "
        "aucun modèle (XGBoost, Prophet) ne bat de façon fiable cette référence. Quand c'est le cas, la valeur "
        "centrale affichée est le dernier cours et seul l'intervalle d'incertitude est informatif.")


@router.get("/alerts", response_model=list[AlertOut])
def alerts(days: int = Query(7, ge=1, le=60, description="publications des N derniers jours"),
           ticker: str | None = None, db: Session = Depends(get_db)):
    """Documents de société récents (avis, convocations, communiqués, notations...) : un titre qui vient de publier
    s'agite en moyenne ~20 % de plus (étude d'événements). Signal d'alerte, pas une prévision de direction."""
    since = (datetime.now() - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    q = (select(Document).where(Document.ticker.is_not(None), Document.published_at >= since,
                                *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS])
         .order_by(Document.published_at.desc()).limit(300))
    if ticker:
        q = q.where(Document.ticker == ticker.strip().upper())
    return [AlertOut(ticker=d.ticker, doc_type=d.doc_type, title=d.title, published_at=d.published_at, url=d.url,
                     source=d.source) for d in db.scalars(q).all()]


@router.get("/evaluation", response_model=EvaluationOut)
def evaluation(horizon: int = Query(5, ge=1, le=30), db: Session = Depends(get_db)):
    """Dernier entraînement de chaque titre : modèle retenu et gain par rapport à la référence."""
    runs = db.scalars(select(ModelRun).where(ModelRun.horizon == horizon).order_by(ModelRun.created_at.desc())).all()
    latest: dict[str, ModelRun] = {}
    for r in runs:
        latest.setdefault(r.ticker, r)
    items = [EvaluationItem(ticker=r.ticker, horizon=r.horizon, model=r.model_name, skill_vs_naive=r.skill_vs_naive,
                            rmse=r.rmse, trained_at=r.created_at) for r in sorted(latest.values(), key=lambda r: r.ticker)]
    skills = [i.skill_vs_naive for i in items if i.skill_vs_naive is not None]
    return EvaluationOut(n_models=len(items), n_beating_naive=sum(1 for s in skills if s > 0),
                         median_skill=float(np.median(skills)) if skills else None, note=NOTE, items=items)
