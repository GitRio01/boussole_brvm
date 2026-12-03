"""Exporte dans un fichier local le texte des états financiers que le lecteur n'a pas pu exploiter (aucune écriture en base).

    python -m scripts.export_failed_statements                      # « total actif ou capitaux propres introuvable », sociétés cotées reconnues
    python -m scripts.export_failed_statements --all-reasons        # tous les échecs
    python -m scripts.export_failed_statements --include-unlinked   # aussi les documents sans société cotée reconnue
    python -m scripts.export_failed_statements --out ../data/raw/echecs_etats.jsonl

Sortie : un fichier JSON Lines (un document par ligne : id, ticker, titre, url, motif, longueur, groupe, texte tronqué à --max-chars).
Sert à travailler sur beaucoup de documents d'un coup, hors connexion à la base.
"""
import argparse
import json
import re
from pathlib import Path

from sqlalchemy import select

from app.collectors.financial_statements import code_from_title, parse_statement
from app.config import setup_logging
from app.database import SessionLocal, check_connection
from app.models import Document
from app.pipeline.balance_sheets import CHUNK, _retry

MAIN_REASON = "total actif ou capitaux propres introuvable"


def bucket(text: str) -> str:
    low = text.lower()
    ta = bool(re.search(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.)?actif", low))
    cp = bool(re.search(r"capitaux propres|fonds propres|situation nette", low))
    return "both" if ta and cp else "actif" if ta else "cp" if cp else "none"


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default="../data/raw/echecs_etats.jsonl")
    p.add_argument("--all-reasons", action="store_true", help="exporter tous les échecs, pas seulement le motif principal")
    p.add_argument("--include-unlinked", action="store_true", help="inclure les documents sans société cotée reconnue")
    p.add_argument("--max-chars", type=int, default=80000, help="longueur maximale du texte exporté par document")
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with SessionLocal() as db, out.open("w", encoding="utf-8") as fh:
        ids = _retry(db, lambda: list(db.scalars(select(Document.id).where(Document.doc_type == "etats_financiers",
                                                                             Document.text.is_not(None), Document.needs_ocr.is_(False)))))
        db.commit()
        for k in range(0, len(ids), CHUNK):
            chunk = ids[k:k + CHUNK]
            rows = _retry(db, lambda: db.execute(select(Document.id, Document.title, Document.ticker, Document.text, Document.url)
                                                 .where(Document.id.in_(chunk))).all())
            db.commit()
            for _id, title, ticker, text, url in rows:
                if not a.include_unlinked and not (ticker or code_from_title(title or "")):
                    continue
                res, why = parse_statement(title or "", text or "")
                if res is not None or (not a.all_reasons and why != MAIN_REASON):
                    continue
                fh.write(json.dumps({"id": _id, "ticker": ticker, "title": title, "url": url, "reason": why, "length": len(text or ""),
                                     "bucket": bucket(text or ""), "text": (text or "")[:a.max_chars]}, ensure_ascii=False) + "\n")
                n += 1
    print(f"{n} documents exportés -> {out.resolve()} ({out.stat().st_size / 1e6:.1f} Mo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
