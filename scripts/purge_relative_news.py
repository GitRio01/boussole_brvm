"""Supprime les actualités enregistrées avec un lien relatif (bug corrigé) : python -m scripts.purge_relative_news"""
from sqlalchemy import delete

from app.database import SessionLocal
from app.models import NewsArticle

with SessionLocal() as db:
    n = db.execute(delete(NewsArticle).where(~NewsArticle.url.like("http%"))).rowcount
    db.commit()
print(f"{n} actualité(s) supprimée(s)")
