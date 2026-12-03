r"""Exporte les passages « dividende » des documents officiels, pour écrire l'extraction des montants et des dates de paiement.

    ..\.venv\Scripts\python.exe -m scripts.exporter_extraits_dividendes

Écrit data/raw/extraits_dividendes.jsonl : un document par ligne (type, ticker, date, titre, url, passages autour du mot « dividende »),
pour les convocations d'AG, projets de résolution, avis (calendriers de paiement) et communiqués d'émetteurs. Rien n'est modifié en base.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import Document

TYPES = ("convocations_ag", "projets_resolution", "avis", "communiques_emetteurs")


def passages(texte: str, largeur: int = 350, maxi: int = 4) -> list[str]:
    out, dernier = [], -10**9
    for m in re.finditer(r"dividende", texte, re.I):
        if m.start() - dernier < largeur:
            continue
        dernier = m.start()
        out.append(re.sub(r"\s+", " ", texte[max(0, m.start() - largeur // 2): m.end() + largeur]).strip())
        if len(out) >= maxi:
            break
    return out


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sortie", default="../data/raw/extraits_dividendes.jsonl")
    a = p.parse_args()
    n, par = 0, Counter()
    Path(a.sortie).parent.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db, open(a.sortie, "w", encoding="utf-8") as f:
        for d in db.scalars(select(Document).where(Document.doc_type.in_(TYPES)).order_by(Document.published_at)):
            if not d.text or not re.search(r"dividende", d.text, re.I):
                continue
            f.write(json.dumps({"id": d.id, "type": d.doc_type, "ticker": d.ticker, "company": d.company,
                                "date": d.published_at.date().isoformat() if d.published_at else None, "titre": d.title, "url": d.url,
                                "passages": passages(d.text)}, ensure_ascii=False) + "\n")
            n += 1
            par[(d.doc_type, d.published_at.year if d.published_at else None)] += 1
    print(f"{n} documents exportés -> {Path(a.sortie).resolve()}")
    for (t, y), c in sorted(par.items(), key=lambda x: (x[0][0], x[0][1] or 0)):
        print(f"  {t:<22} {y}: {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
