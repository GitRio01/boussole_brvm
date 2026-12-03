r"""Avons-nous tous les exercices ? Couverture par titre : cours, états financiers Sika, dividendes, bilans lus dans les PDF.

    ..\.venv\Scripts\python.exe -m scripts.audit_exercices
    ..\.venv\Scripts\python.exe -m scripts.audit_exercices --ticker SNTS.SN

Pour chaque action : première et dernière année de cours, puis, pour chaque source, les exercices présents et les TROUS entre le
premier et le dernier exercice. « Attendus » = de max(1re année de cours, 1er exercice de la source) à l'exercice le plus récent
clos (année précédente, ou l'année en cours après avril). Détail : data/raw/audit_exercices.csv (une ligne par titre et par exercice).
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import func, select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import BalanceSheet, Dividend, FinancialStatement, Instrument, MarketPrice
from app.routers.fundamentals import dividend_map


def plages(annees: set[int]) -> str:
    """{2015,2016,2017,2020} -> « 2015-2017, 2020 »."""
    out, deb, prev = [], None, None
    for a in sorted(annees):
        if deb is None:
            deb = prev = a
        elif a == prev + 1:
            prev = a
        else:
            out.append(f"{deb}-{prev}" if prev > deb else str(deb))
            deb = prev = a
    if deb is not None:
        out.append(f"{deb}-{prev}" if prev > deb else str(deb))
    return ", ".join(out) or "—"


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ticker")
    p.add_argument("--sortie", default="../data/raw/audit_exercices.csv")
    a = p.parse_args()
    today = date.today()
    dernier_clos = today.year - 1 if today.month >= 5 else today.year - 2   # l'exercice N est publié au printemps N+1 (avant mai, N-1 est le dernier attendu)
    lignes = []
    with SessionLocal() as db:
        insts = [(i.id, i.ticker) for i in db.execute(select(Instrument.id, Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker))
                 if not a.ticker or i.ticker == a.ticker.upper()]
        debut_cours = {i: d for i, d in db.execute(select(MarketPrice.instrument_id, func.min(MarketPrice.session_date)).group_by(MarketPrice.instrument_id))}
        fin = {t: {r.year for r in db.scalars(select(FinancialStatement).where(FinancialStatement.ticker == t))} for _, t in insts}
        etat = {t: {r.year for r in db.scalars(select(FinancialStatement).where(FinancialStatement.ticker == t, FinancialStatement.revenue.is_not(None)))} for _, t in insts}
        bil = {}
        for _, t in insts:
            bil[t] = {r.year for r in db.scalars(select(BalanceSheet).where(BalanceSheet.ticker == t, BalanceSheet.total_assets.is_not(None)))}
        dm = dividend_map(db)
    print(f"Dernier exercice attendu : {dernier_clos}\n")
    print(f"{'titre':<10} {'cours depuis':<12} | {'chiffres Sika':<40} | {'dividendes':<40} | {'bilans PDF':<40}")
    for iid, t in insts:
        y0 = debut_cours[iid].year if iid in debut_cours else None
        sources = {"chiffres": etat[t], "dividendes": set(dm.get(t, {})), "bilans": bil[t]}
        cellules = []
        for nom, ans in sources.items():
            if ans:
                attendus = set(range(max(min(ans), y0 or min(ans)), dernier_clos + 1))
                trous = attendus - ans
                cellules.append(f"{plages(ans)}" + (f" (manque {plages(trous)})" if trous else ""))
                for an in sorted(attendus):
                    lignes.append({"ticker": t, "source": nom, "exercice": an, "present": an in ans})
            else:
                cellules.append("aucun")
                lignes.append({"ticker": t, "source": nom, "exercice": None, "present": False})
        print(f"{t:<10} {str(y0 or '—'):<12} | {cellules[0][:40]:<40} | {cellules[1][:40]:<40} | {cellules[2][:40]:<40}")
    df = pd.DataFrame(lignes)
    if not df.empty:
        print("\n=== Synthèse ===")
        for nom, g in df.groupby("source"):
            g = g[g.exercice.notna()]
            print(f"{nom:<11}: {int(g.present.sum())}/{len(g)} exercices présents ({g.present.mean():.0%}) ; titres sans aucune donnée : "
                  f"{df[(df.source == nom) & df.exercice.isna()].ticker.nunique()}")
        Path(a.sortie).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(a.sortie, index=False)
        print(f"Détail : {Path(a.sortie).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
