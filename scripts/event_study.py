r"""Les avis / communiqués / publications font-ils bouger le cours ? (étude d'événements)

    ..\.venv\Scripts\python.exe -m scripts.event_study --from-year 2018
    ..\.venv\Scripts\python.exe -m scripts.event_study --from-year 2015 --draws 500

Lecture : « car_0_5 » = rendement anormal cumulé (titre − marché) de J0 à J+5 ; « car_m5_m1 » = les 5 séances AVANT
(≠ 0 : information qui fuit ou publication tardive) ; « agitation » = amplitude des variations après / avant
(> 1 : le titre s'agite après la publication). « _p » = p-valeur empirique contre des dates tirées au hasard
(< 0,05 = sort de ce que le hasard produit ; avec une douzaine de groupes testés, ne retenir que p < 0,005). Résultats détaillés dans data\event_study.csv.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app import models  # noqa: F401
from app.config import setup_logging
from app.database import SessionLocal
from app.ml.event_study import abnormal_returns, measure, placebo, summarize
from app.models import Document
from app.pipeline.adjust import load_adjusted_history

EXCLUS = ("bceao", "bulletin_mensuel", "stats_trimestrielles", "donnees_economiques", "boc")


def _retry(fn, tries: int = 4):
    for i in range(tries):
        try:
            with SessionLocal() as db:
                out = fn(db)
                db.commit()
                return out
        except DBAPIError:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-year", type=int, default=2018)
    ap.add_argument("--draws", type=int, default=300, help="tirages placebo")
    ap.add_argument("--match", default="annee", choices=["annee", "mois", "aucun"],
                    help="appariement du placebo : même année (défaut), même année+mois, ou aucun")
    ap.add_argument("--min-events", type=int, default=15, help="taille minimale d'un groupe pour être affiché")
    ap.add_argument("--out", default=str(Path("data") / "event_study.csv"))
    a = ap.parse_args()

    rows = _retry(lambda db: db.execute(select(Document.ticker, Document.published_at, Document.doc_type)
                                        .where(Document.ticker.is_not(None), Document.published_at.is_not(None))).all())
    ev = pd.DataFrame(rows, columns=["ticker", "date", "doc_type"])
    ev = ev[~ev["doc_type"].str.startswith(EXCLUS)]
    ev = ev[pd.to_datetime(ev["date"]).dt.year >= a.from_year].drop_duplicates(["ticker", "date", "doc_type"])
    print(f"{len(ev)} événements (documents liés à un titre, depuis {a.from_year}), {ev['ticker'].nunique()} titres")

    closes = {}
    for t in sorted(set(ev["ticker"]) | set(_retry(lambda db: db.scalars(
            select(models.Instrument.ticker).where(models.Instrument.instrument_type == "action")).all()))):
        try:
            closes[t] = _retry(lambda db, t=t: load_adjusted_history(db, t))
        except ValueError:
            continue
    ar = abnormal_returns(closes)
    measured = measure(ar, ev)
    print(f"{len(measured)} événements mesurables (≥ 65 séances avant, ≥ 5 après)\n")
    measured["periode"] = pd.to_datetime(measured["date"]).dt.year.map(lambda y: "2018-2022" if y <= 2022 else "2023-2026")
    groups = {"TOUS": measured}
    for k, g in measured.groupby("doc_type"):
        groups[k] = g
    for k, g in measured.groupby("periode"):
        groups[f"[{k}]"] = g
    table = []
    for name, g in groups.items():
        if len(g) >= a.min_events or name == "TOUS":
            null = placebo(ar, g, n_draws=a.draws if name == "TOUS" else min(a.draws, 150), match=a.match)
            table.append({"groupe": name, **summarize(g, null)})
    # 12 groupes testés x 5 mesures : à 5 %, quelques « p < 0,05 » sortent par hasard. Seuil prudent : p < 0,005.
    out = pd.DataFrame(table)
    pd.set_option("display.width", 200)
    print(out.round(4).to_string(index=False))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    measured.to_csv(a.out, sep=";", index=False)
    print(f"\nDétail par événement : {a.out}")


if __name__ == "__main__":
    main()
