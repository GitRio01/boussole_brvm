r"""Jusqu'où remontent les données, titre par titre ? LECTURE SEULE.

    ..\.venv\Scripts\python.exe -m scripts.profondeur_donnees

Pour chaque action : première / dernière séance et nombre de séances en base, années couvertes par les états financiers Sika, les bilans,
les dividendes, et nombre de documents (rapports, états financiers) par année de publication. Sert à savoir si une coupure vers 2021
vient de la base (donnée jamais collectée) ou de l'affichage (donnée présente mais non montrée). Écrit data/audit/profondeur.csv.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import case, func, select

from app import models  # noqa: F401
from app.config import PROJECT_ROOT
from app.database import SessionLocal, engine
from app.models import BalanceSheet, Dividend, Document, FinancialStatement, Instrument, MarketPrice, PaidDividend


def plage(s: pd.Series) -> str:
    s = s.dropna().astype(int)
    return "—" if s.empty else (f"{s.min()}-{s.max()} ({s.nunique()})" if s.min() != s.max() else str(s.min()))


def main() -> None:
    pd.set_option("display.width", 220, "display.max_rows", 200, "display.max_columns", 30)
    print("Base :", engine.url.render_as_string(hide_password=True))
    with SessionLocal() as db:
        px = pd.DataFrame(db.execute(select(Instrument.ticker, func.min(MarketPrice.session_date), func.max(MarketPrice.session_date), func.count(MarketPrice.id),
                                            func.sum(case((MarketPrice.open.is_not(None), 1), else_=0)))
                                     .join(MarketPrice, MarketPrice.instrument_id == Instrument.id).where(Instrument.instrument_type == "action")
                                     .group_by(Instrument.ticker)).all(), columns=["ticker", "premiere", "derniere", "seances", "avec_ouverture"])
        fs = pd.DataFrame(db.execute(select(FinancialStatement.ticker, FinancialStatement.year)).all(), columns=["ticker", "year"])
        bs = pd.DataFrame(db.execute(select(BalanceSheet.ticker, BalanceSheet.year)).all(), columns=["ticker", "year"])
        dv = pd.DataFrame(db.execute(select(Dividend.ticker, Dividend.year)).all(), columns=["ticker", "year"])
        pdv = pd.DataFrame(db.execute(select(PaidDividend.ticker, PaidDividend.year)).all(), columns=["ticker", "year"])
        dc = pd.DataFrame(db.execute(select(Document.ticker, Document.doc_type, Document.published_at)).all(), columns=["ticker", "type", "pub"])
    dc["an"] = pd.to_datetime(dc["pub"]).dt.year
    out = px.sort_values("ticker").set_index("ticker")
    out["premiere"] = pd.to_datetime(out["premiere"]).dt.date
    for nom, d in (("états fin. Sika", fs), ("bilans", bs), ("dividendes Sika", dv), ("dividendes versés", pdv)):
        out[nom] = d.groupby("ticker")["year"].apply(plage)
    out["documents (années)"] = dc.groupby("ticker")["an"].apply(plage)
    out = out.fillna("—")
    print(out.drop(columns=["derniere"]).to_string())
    avant = (pd.to_datetime(px["premiere"]).dt.year < 2021).sum()
    print(f"\nActions dont les cours commencent avant 2021 : {avant} sur {len(px)}")
    print(f"Actions avec états financiers Sika avant 2021 : {fs[fs['year'] < 2021]['ticker'].nunique()} ; bilans avant 2021 : {bs[bs['year'] < 2021]['ticker'].nunique()} ; "
          f"dividendes avant 2021 : {dv[dv['year'] < 2021]['ticker'].nunique()}")
    print("\nDocuments par année de publication et type (top) :")
    print(dc.groupby(["an", "type"]).size().unstack(fill_value=0).tail(14).to_string())
    d = PROJECT_ROOT / "data" / "audit"; d.mkdir(parents=True, exist_ok=True)
    out.to_csv(d / "profondeur.csv", encoding="utf-8-sig"); print(f"\nÉcrit : {d / 'profondeur.csv'}")


if __name__ == "__main__":
    main()
