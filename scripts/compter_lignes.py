r"""Compte les lignes de la base : cours (par type et par source), intraday, actualités, documents, dividendes…

    python -m scripts.compter_lignes            # totaux
    python -m scripts.compter_lignes --titres   # + nombre de lignes de cours par titre
"""
import sys

from sqlalchemy import func, select

from app.database import SessionLocal, check_connection
from app.models import (BalanceSheet, BondQuote, Dividend, Document, FinancialStatement, Instrument, IntradayQuote,
                        MacroObservation, MarketPrice, NewsArticle, PaidDividend)


def main() -> int:
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL dans .env.")
        return 2
    with SessionLocal() as db:
        n = lambda q: db.scalar(q) or 0  # noqa: E731
        print("== Lignes de cours (table cours_marche)")
        print(f"Total : {n(select(func.count()).select_from(MarketPrice)):,}".replace(",", " "))
        par_type = db.execute(select(Instrument.instrument_type, func.count(), func.count(func.distinct(MarketPrice.instrument_id)))
                              .join(Instrument, Instrument.id == MarketPrice.instrument_id).group_by(Instrument.instrument_type)).all()
        for t, c, k in par_type:
            print(f"  {t:<10} {c:>9,} lignes  ({k} titres)".replace(",", " "))
        print("  par source :")
        for s, c in db.execute(select(MarketPrice.source, func.count()).group_by(MarketPrice.source).order_by(func.count().desc())):
            print(f"    {str(s):<12} {c:>9,}".replace(",", " "))
        d0, d1 = db.execute(select(func.min(MarketPrice.session_date), func.max(MarketPrice.session_date))).one()
        print(f"  période : {d0} -> {d1}  ({n(select(func.count(func.distinct(MarketPrice.session_date))))} séances différentes)")
        print("== Autres tables")
        for nom, mod in [("cours_intraday (relevés en direct)", IntradayQuote), ("actualités", NewsArticle), ("documents / communiqués", Document),
                         ("dividendes", Dividend), ("dividendes versés", PaidDividend), ("états financiers Sika", FinancialStatement),
                         ("bilans", BalanceSheet), ("cotations obligations", BondQuote), ("observations macro", MacroObservation)]:
            try:
                print(f"  {nom:<36} {n(select(func.count()).select_from(mod)):>9,}".replace(",", " "))
            except Exception:  # noqa: BLE001 - table absente (python -m scripts.init_db la crée)
                db.rollback()
                print(f"  {nom:<36} table absente")
        if "--titres" in sys.argv:
            print("== Lignes de cours par titre (les moins fournis en premier)")
            q = (select(Instrument.ticker, func.count(), func.min(MarketPrice.session_date), func.max(MarketPrice.session_date))
                 .join(MarketPrice, MarketPrice.instrument_id == Instrument.id).group_by(Instrument.ticker).order_by(func.count()))
            for t, c, a, b in db.execute(q):
                print(f"  {t:<10} {c:>6}  {a} -> {b}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
