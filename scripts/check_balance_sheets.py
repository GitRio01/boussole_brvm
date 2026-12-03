"""Contrôle rapide de la table balance_sheets (nombre de lignes et exercices écartés par les contrôles de continuité)."""
from sqlalchemy import text

from app.database import SessionLocal

ECARTES = [("BOAN.NE", 2012), ("BOAN.NE", 2014), ("SEMC.CI", 2008), ("STBC.CI", 2022)]

with SessionLocal() as db:
    print("lignes en base :", db.execute(text("select count(*) from balance_sheets")).scalar())
    for t, y in ECARTES:
        n = db.execute(text("select count(*) from balance_sheets where ticker = :t and year = :y"), {"t": t, "y": y}).scalar()
        print(f"{t} {y} : {'ENCORE EN BASE' if n else 'absent (correct)'}")
