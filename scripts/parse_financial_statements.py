"""Relit les états financiers déjà téléchargés (aucun téléchargement) et affiche ce qui a été compris, titre par titre.

    python -m scripts.parse_financial_statements                    # relit tout, enregistre, affiche le bilan de la lecture
    python -m scripts.parse_financial_statements --ticker SCRC.CI   # un seul titre, avec les lignes sources de chaque chiffre
    python -m scripts.parse_financial_statements --dry-run          # n'écrit rien en base
    python -m scripts.parse_financial_statements --list-failures    # titres des états non exploités et raison

À utiliser après une correction du lecteur (app/collectors/financial_statements.py) : le texte des PDF est déjà en base.
"""
import argparse

from app.config import setup_logging
from app.database import SessionLocal, check_connection
from app.pipeline import balance_sheets

KEYS = ("total_assets", "equity", "financial_debt", "cash_assets", "cash_liabilities", "net_income")


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ticker")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--list-failures", action="store_true")
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    with SessionLocal() as db:
        rep = balance_sheets.run(db, only_ticker=a.ticker, dry_run=a.dry_run)
    print(f"{rep['n_docs']} états lus, {rep['n_candidates']} exercices candidats, {rep['n_rows']} retenus, {rep['changed']} modifiés en base.")
    if rep["skipped"]:
        print("Non exploités :", ", ".join(f"{k} ({v})" for k, v in rep["skipped"].most_common()))
    if rep["ocr_pending"]:
        print(f"{rep['ocr_pending']} PDF scannés sans texte (OCR : python -m scripts.ocr_pending).")
    if a.list_failures or a.ticker:
        for t in rep["unlinked"]:
            print("  société non reconnue :", t)
    print(f"\n{'titre':9s} {'ex.':5s} {'cadre':9s} {'périm.':9s} " + " ".join(f"{k[:11]:>12s}" for k in KEYS) + "  remarques")
    for r in sorted(rep["chosen"], key=lambda r: (r["ticker"], r["year"])):
        d = r["data"]
        vals = " ".join(f"{d[k]:12,.0f}".replace(",", " ") if d.get(k) is not None else f"{'—':>12s}" for k in KEYS)
        notes = ("N-1 " if r["from_previous"] else "") + "; ".join(r["warnings"])
        print(f"{r['ticker']:9s} {r['year']:<5d} {r['framework']:9s} {r['scope']:9s} {vals}  {notes}")
    if a.ticker:
        print("\nLignes sources (ce que le lecteur a vu) :")
        seen = set()
        for r in sorted(rep["chosen"], key=lambda r: r["year"]):
            if r["doc_url"] in seen:
                continue
            seen.add(r["doc_url"])
            print(f"  {r['title']}\n    {r['doc_url']}")
            for k, line in r["evidence"].items():
                print(f"    {k:17s} <- {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
