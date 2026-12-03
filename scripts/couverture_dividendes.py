"""Couverture des dividendes par action : pour chaque titre, d'où vient le dividende de chaque exercice (tableau Sika, fiche chiffrée Sika,
document officiel) et quels exercices n'ont aucun montant. Lecture seule.   Usage : python -m scripts.couverture_dividendes"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select

from app.database import SessionLocal
from app.models import FinancialStatement, Instrument, PaidDividend
from app.routers.fundamentals import dividend_map


def main() -> None:
    with SessionLocal() as db:
        actions = [i.ticker for i in db.scalars(select(Instrument).where(Instrument.instrument_type == "action")).all()]
        sika = dividend_map(db, avec_documents=False)
        tout = dividend_map(db)
        fiches = {(f.ticker, f.year): f.dividend_ps for f in db.scalars(select(FinancialStatement))}
        docs = {(p.ticker, p.year) for p in db.scalars(select(PaidDividend))}
    rows, vides = [], []
    for t in sorted(actions):
        ann = sorted(set(y for (tk, y) in fiches if tk == t) | set(tout.get(t, {})))
        if not ann:
            vides.append(t)
            continue
        manque = [y for y in range(min(ann), max(ann) + 1) if y not in tout.get(t, {})]
        zero = [y for y in manque if fiches.get((t, y)) is not None and fiches[(t, y)] == 0]
        rows.append({"ticker": t, "de": min(ann), "a": max(ann), "exercices_sika": len(sika.get(t, {})), "documents_seuls": len(tout.get(t, {})) - len(sika.get(t, {})),
                     "exercices_sans_montant": ", ".join(map(str, manque)) or "—", "dividende_nul_publie": ", ".join(map(str, zero)) or "—"})
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 200, "display.max_colwidth", 60, "display.max_rows", 200)
    print(df.to_string(index=False))
    print(f"\n{len(df)} actions avec des exercices ; {len(vides)} sans aucun chiffre ni dividende : {', '.join(vides) or '—'}")
    print(f"Actions avec au moins un exercice sans montant : {(df['exercices_sans_montant'] != '—').sum()}")
    from pathlib import Path
    sortie = Path("../data/raw/couverture_dividendes.csv")
    sortie.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(sortie, index=False, encoding="utf-8-sig")
    print(f"Détail : {sortie.resolve()}")


if __name__ == "__main__":
    main()
