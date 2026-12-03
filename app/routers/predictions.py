"""Endpoint de prévision. Le socle de départ renvoyait 501 (non implémenté) : il fonctionne maintenant."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from datetime import timedelta

import pandas as pd

from sqlalchemy import func, not_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.features.alternative import EXCLUS_DOCS
from app.ml.predict import RECENT_DAYS, WIDEN_AFTER_DOCUMENT, artifact_path, load_artifact, predict_from_history
from app.models import Document
from app.pipeline.adjust import load_adjusted_history
from app.routers.stocks import get_instrument_or_404
from app.ml.scenario import scenario_from_history
from app.schemas import PredictionOut, ScenarioOut

router = APIRouter(tags=["Prédictions"])


def _recent_documents(db: Session, ticker: str, history: pd.DataFrame) -> int:
    """Documents de la société publiés dans les RECENT_DAYS jours avant la dernière séance."""
    if not len(history):
        return 0
    since = pd.Timestamp(history["session_date"].iloc[-1]).to_pydatetime() - timedelta(days=RECENT_DAYS)
    return db.scalar(select(func.count()).select_from(Document).where(
        Document.ticker == ticker, Document.published_at >= since,
        *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS])) or 0


@router.get("/predict/{ticker}", response_model=PredictionOut)
def predict(ticker: str, horizon: int = Query(5, ge=1, le=30, description="séances à venir"),
            db: Session = Depends(get_db)):
    """Prévision du cours à J+horizon avec intervalle à 90 % (calibré hors échantillon)."""
    inst = get_instrument_or_404(db, ticker)
    if not artifact_path(inst.ticker, horizon).exists():
        raise HTTPException(404, f"Aucun modèle entraîné pour {inst.ticker} à {horizon} séances. "
                                 f"Lancer : python -m app.ml.train --ticker {inst.ticker} --horizon {horizon}")
    artifact = load_artifact(inst.ticker, horizon)
    # 120 séances suffisent pour calculer tous les indicateurs (le plus long = SMA 50).
    history = load_adjusted_history(db, inst.ticker, limit=120)  # ajusté des fractionnements
    n_docs = _recent_documents(db, inst.ticker, history)
    widen = WIDEN_AFTER_DOCUMENT if n_docs else 1.0
    try:
        result = predict_from_history(artifact, history, widen=widen)
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    return PredictionOut(ticker=inst.ticker, recent_documents=int(n_docs), interval_widened=bool(n_docs),
                         central_is_last_close=result["model"] != "xgboost", **result)


@router.get("/scenario/{ticker}", response_model=ScenarioOut)
def scenario(ticker: str, horizon: int = Query(20, ge=1, le=120, description="séances à venir"),
             db: Session = Depends(get_db)):
    """Scénario de risque à horizon libre (20, 60 séances...) : dernier cours + intervalle à 90 % historique.
    L'intervalle est élargi de 20 % si la société a publié un document ces 7 derniers jours."""
    inst = get_instrument_or_404(db, ticker)
    history = load_adjusted_history(db, inst.ticker)
    try:
        result = scenario_from_history(history, horizon)
        n_docs = _recent_documents(db, inst.ticker, history)
        if n_docs:
            result = scenario_from_history(history, horizon, widen=WIDEN_AFTER_DOCUMENT)
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    return ScenarioOut(ticker=inst.ticker, recent_documents=int(n_docs), interval_widened=bool(n_docs), **result)
