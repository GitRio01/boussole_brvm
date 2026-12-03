"""Affiche les lignes clés (total actif, capitaux propres, résultat…) des états financiers d'un titre, pour vérifier une valeur à la main.

    python -m scripts.show_statement ABJC.CI 2008 2009
    python -m scripts.show_statement FTSC.CI 2024 2025 --all-lines
"""
import argparse
import re

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Document

KEY = re.compile(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.)?actif|^total\b|capital|primes|r[ée]serves?|report|r[ée]sultat|capitaux propres|"
                 r"dividende|dettes? financi|bilan|exercice|en (?:milliers|millions)|unit[ée]", re.I)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ticker")
    p.add_argument("years", nargs="+")
    p.add_argument("--all-lines", action="store_true")
    p.add_argument("--max-lines", type=int, default=70)
    a = p.parse_args()
    with SessionLocal() as db:
        rows = db.execute(select(Document.id, Document.title, Document.url, Document.text)
                          .where(Document.doc_type == "etats_financiers", Document.ticker == a.ticker)).all()
    for _id, title, url, text in rows:
        if not any(y in (title or "") for y in a.years):
            continue
        print("=" * 100, f"\n#{_id} {title}\n{url}\n", "=" * 100, sep="")
        lines = [l for l in (text or "").splitlines() if l.strip() and (a.all_lines or KEY.search(l))]
        print("\n".join(lines[:a.max_lines]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
