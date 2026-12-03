r"""Combien de données a-t-on, et suffisent-elles pour chaque méthode ?

    ..\.venv\Scripts\python.exe -m scripts.compter_donnees

Lecture seule : compte les séances de cours par titre, les tables d'appoint (actualités, états financiers, dividendes,
macro) et dit, méthode par méthode, combien de titres ont assez d'historique.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import func, select

from app import models  # noqa: F401
from app.database import SessionLocal
from app.models import (BalanceSheet, Document, Dividend, FinancialStatement, Instrument, MacroObservation, MarketPrice,
                        NewsArticle, PaidDividend)

# (méthode, séances minimales, pourquoi)
SEUILS = [
    ("Indicateurs techniques (MM200, RSI…)", 250, "MM 200 + un an de recul"),
    ("Cône d'incertitude / scénario de risque", 500, "assez de fenêtres de rendement à 60-250 séances"),
    ("Canal de tendance, statistiques (page Analyse)", 750, "≈ 3 ans, minimum exigé par la plateforme"),
    ("XGBoost (validation en 5 plis)", 1000, "5 plis temporels avec écart : ≈ 200 séances par pli de test"),
    ("ARIMA / SARIMA / régression (étude en cours)", 750, "≈ 3 ans, de quoi estimer et tester hors échantillon"),
]


def main() -> None:
    pd.set_option("display.width", 200)
    with SessionLocal() as db:
        lignes = db.execute(select(Instrument.ticker, Instrument.instrument_type, func.count(MarketPrice.id), func.min(MarketPrice.session_date),
                                   func.max(MarketPrice.session_date)).join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                            .group_by(Instrument.ticker, Instrument.instrument_type)).all()
        autres = {nom: db.scalar(select(func.count()).select_from(m)) for nom, m in
                  (("Actualités", NewsArticle), ("Documents (avis, rapports)", Document), ("États financiers (titre × année)", FinancialStatement),
                   ("Bilans (titre × année)", BalanceSheet), ("Dividendes Sika", Dividend), ("Dividendes versés (documents)", PaidDividend),
                   ("Observations macro", MacroObservation))}
        total = db.scalar(select(func.count(MarketPrice.id)))
    if not lignes:
        print("Aucun cours en base (mauvaise base ? vérifier DATABASE_URL dans .env).")
        return
    df = pd.DataFrame(lignes, columns=["ticker", "type", "seances", "debut", "fin"])
    act = df[df["type"] == "action"] if (df["type"] == "action").any() else df
    print(f"COURS : {total:,} lignes, {len(df)} instruments ({len(act)} actions), du {df['debut'].min()} au {df['fin'].max()}".replace(",", " "))
    s = act["seances"]
    print(f"Séances par action : min {s.min()}, médiane {int(s.median())}, moyenne {int(s.mean())}, max {s.max()}")
    print("\nSuffisance par méthode (nombre d'actions ayant assez de séances) :")
    for nom, seuil, why in SEUILS:
        n = int((s >= seuil).sum())
        print(f"  {nom:<50} ≥ {seuil:>4} séances : {n:>3}/{len(act)}   ({why})")
    print("\nHistorique le plus court :")
    print(act.sort_values("seances").head(8)[["ticker", "seances", "debut"]].to_string(index=False))
    print("\nHistorique le plus long :")
    print(act.sort_values("seances", ascending=False).head(8)[["ticker", "seances", "debut"]].to_string(index=False))
    print("\nAutres données :")
    for k, v in autres.items():
        print(f"  {k:<36} {v:>8}")
    print(f"\nRepère : ~250 séances par an ; en médiane {int(s.median())} séances ({s.median() / 250:.1f} ans) par action.")


if __name__ == "__main__":
    main()
