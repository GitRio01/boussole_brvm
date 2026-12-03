"""Connexion à la base de données (SQLAlchemy 2.x).

Fonctionne avec PostgreSQL (local ou Supabase) et, en repli, SQLite.
"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def normalize_database_url(url: str) -> str:
    """Force le pilote `psycopg` (v3) pour PostgreSQL.

    Supabase et la plupart des hébergeurs fournissent une URL `postgresql://...`
    (ou `postgres://...`) qui, pour SQLAlchemy, désigne l'ancien pilote psycopg2
    non installé ici. On la réécrit donc en `postgresql+psycopg://...`.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def make_engine(url: str | None = None) -> Engine:
    url = normalize_database_url(url or settings.database_url)
    if url.startswith("sqlite"):
        # check_same_thread=False : FastAPI traite les requêtes dans plusieurs threads.
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping : teste la connexion avant usage (évite les erreurs après une mise en veille).
    # pool_recycle + keepalives TCP : Supabase / le routeur coupent les connexions silencieuses (mise en veille, longs téléchargements).
    return create_engine(url, pool_pre_ping=True, pool_recycle=240,
                         connect_args={"keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 5})


engine: Engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Classe de base de tous les modèles ORM."""


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI : une session par requête, toujours refermée."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def backend_name() -> str:
    """'postgresql' ou 'sqlite' : le moteur réellement utilisé."""
    return engine.dialect.name


def check_connection() -> bool:
    """Vrai si la base répond à un `SELECT 1`."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - on veut juste un booléen pour /health
        return False
