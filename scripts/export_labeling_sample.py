r"""Exporte un échantillon d'articles à étiqueter à la main (étape 4 : mesurer le sentiment).

    ..\.venv\Scripts\python.exe -m scripts.export_labeling_sample --n 120

Ouvre data\sentiment_a_etiqueter.csv dans Excel, remplis la colonne `label` avec positif / neutre / negatif
(du point de vue d'un investisseur de la BRVM : la nouvelle est-elle plutôt bonne, neutre ou mauvaise ?),
puis lance scripts.evaluate_sentiment. Le score automatique n'est volontairement PAS affiché (pas d'influence).
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from sqlalchemy import select

from app import models  # noqa: F401
from app.database import SessionLocal
from app.models import NewsArticle

OUT = Path("data") / "sentiment_a_etiqueter.csv"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    with SessionLocal() as db:
        rows = db.execute(select(NewsArticle.id, NewsArticle.source, NewsArticle.title,
                                 NewsArticle.content)).all()
    rows = [r for r in rows if r.title and (r.content or "").strip()]
    random.Random(args.seed).shuffle(rows)
    sample = rows[:args.n]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "source", "titre", "extrait", "label"])
        for r in sample:
            w.writerow([r.id, r.source, r.title.strip(), " ".join(r.content.split())[:600], ""])
    print(f"{len(sample)} articles écrits dans {out} (sur {len(rows)} disponibles)")


if __name__ == "__main__":
    main()
