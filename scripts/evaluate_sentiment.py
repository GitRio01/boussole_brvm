r"""Compare le score de sentiment aux étiquettes humaines.

    ..\.venv\Scripts\python.exe -m scripts.evaluate_sentiment --path data\sentiment_a_etiqueter.csv
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from sqlalchemy import select

from app import models  # noqa: F401
from app.database import SessionLocal
from app.models import NewsArticle
from app.nlp.evaluation import LABELS, evaluate, normalize_label, score_to_label
from app.nlp.sentiment import SENTIMENT_MODEL, score_sentiment


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", default=str(Path("data") / "sentiment_a_etiqueter.csv"))
    args = ap.parse_args()
    with open(args.path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    labelled = [(int(r["id"]), normalize_label(r.get("label"))) for r in rows]
    bad = [r["id"] for r, (_, lab) in zip(rows, labelled) if r.get("label", "").strip() and lab is None]
    labelled = [(i, lab) for i, lab in labelled if lab]
    if bad:
        print(f"Étiquettes non reconnues (ignorées) pour les id : {', '.join(bad[:15])}")
    if len(labelled) < 30:
        raise SystemExit(f"Seulement {len(labelled)} étiquettes : il en faut au moins 30 (idéalement 100).")
    with SessionLocal() as db:
        texts = {i: (t or "") + ". " + (c or "") for i, t, c in db.execute(
            select(NewsArticle.id, NewsArticle.title, NewsArticle.content)
            .where(NewsArticle.id.in_([i for i, _ in labelled])))}
    ids = [i for i, _ in labelled if i in texts]
    y_true = [lab for i, lab in labelled if i in texts]
    y_pred = [score_to_label(score_sentiment(texts[i])) for i in ids]
    r = evaluate(y_true, y_pred)
    print(f"Modèle : {SENTIMENT_MODEL} | {r['n']} articles étiquetés")
    print(f"Exactitude {r['accuracy']:.1%} (réponse « toujours la classe majoritaire » : {r['baseline_majoritaire']:.1%})")
    print(f"F1 macro {r['f1_macro']:.3f} | F1 par classe : " + ", ".join(f"{c} {v:.2f}" for c, v in r["f1"].items()))
    print("Matrice de confusion (lignes = ta réponse, colonnes = prédiction) :")
    print(f"{'':10}" + "".join(f"{c:>10}" for c in LABELS))
    for t in LABELS:
        print(f"{t:10}" + "".join(f"{r['confusion'][t][p]:>10}" for p in LABELS))


if __name__ == "__main__":
    main()
