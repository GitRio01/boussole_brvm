"""Point d'entrée de l'API FastAPI.  Lancer :  uvicorn app.main:app --reload"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app import database
from app.config import settings, setup_logging
from app.models import Instrument, MarketPrice, NewsArticle
from app.routers import analyse, bonds, canal, dividendes, fundamentals, insights, intraday, market, news, predictions, sectors, sgi, signaux, simulation, stocks


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    try:   # séances écrites en direct sans variation (« — » dans Var. jour) : complétées au démarrage, sans jamais bloquer l'API
        from app.collectors.live import reparer_variations
        with database.SessionLocal() as db:
            reparer_variations(db)
    except Exception:  # noqa: BLE001 - base absente, tables pas encore créées…
        pass
    yield


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)

# Autorise le front React (Vite, http://localhost:5173) à appeler l'API depuis le navigateur.
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_methods=["GET"], allow_headers=["*"])
app.include_router(stocks.router)
app.include_router(canal.router)
app.include_router(dividendes.router)
app.include_router(analyse.router)
app.include_router(news.router)
app.include_router(predictions.router)
app.include_router(insights.router)
app.include_router(market.router)
app.include_router(intraday.router)
app.include_router(bonds.router)
app.include_router(signaux.router)
app.include_router(fundamentals.router)
app.include_router(sectors.router)
app.include_router(sgi.router)
app.include_router(simulation.router)


@app.get("/health", tags=["Système"])
def health():
    """Santé du service : vérifie la connexion à la base et donne l'état des données."""
    ok = database.check_connection()
    info = {"status": "ok" if ok else "degraded", "database": database.backend_name(), "database_reachable": ok}
    if ok:
        try:
            with database.SessionLocal() as db:
                info["instruments"] = db.scalar(select(func.count()).select_from(Instrument))
                info["prices"] = db.scalar(select(func.count()).select_from(MarketPrice))
                info["articles"] = db.scalar(select(func.count()).select_from(NewsArticle))
        except Exception:  # noqa: BLE001 - tables pas encore créées
            info["status"] = "degraded"
            info["hint"] = "Tables absentes : lancer  python -m scripts.init_db"
    return info
