r"""Les publications font-elles bouger l'INDICE (BRVM Composite, BRVM 30) ?

    ..\.venv\Scripts\python.exe -m scripts.event_study_index
    ..\.venv\Scripts\python.exe -m scripts.event_study_index --indices BRVMC BRVM30 --from-year 2016 --draws 300

Événements (un par JOUR de publication, tous titres confondus) :
  societes   : au moins un document de société ce jour-là (avis, communiqués, convocations, notations...)
  ag         : au moins une convocation d'assemblée générale / projet de résolution
  taux_bceao : publication d'un document sur les taux directeurs de la BCEAO
Mesures et placebo : comme scripts.event_study, mais en rendements BRUTS (l'indice est le marché).
Attention : les jours de publication sont nombreux et leurs fenêtres se chevauchent ; la p-valeur compare à des
jours tirés au hasard la même année, ce qui en tient compte en grande partie. Détail : data\event_study_index.csv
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
from app.features.alternative import AG_TYPES, EXCLUS_DOCS
from app.ml.event_study import abnormal_returns, measure, placebo, summarize
from app.models import Document
from app.pipeline.adjust import load_adjusted_history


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


def event_days(docs: pd.DataFrame) -> dict[str, pd.Series]:
    """Jours (dates uniques) par famille d'événement."""
    d = docs.dropna(subset=["date"]).copy()
    d["jour"] = pd.to_datetime(d["date"]).dt.normalize()
    soc = d[~d["doc_type"].str.startswith(EXCLUS_DOCS)]
    return {
        "societes": soc["jour"].drop_duplicates(),
        "ag": soc[soc["doc_type"].isin(AG_TYPES)]["jour"].drop_duplicates(),
        "taux_bceao": d[d["doc_type"] == "bceao_taux_directeurs"]["jour"].drop_duplicates(),
    }


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--indices", nargs="+", default=["BRVMC", "BRVM30"])
    ap.add_argument("--from-year", type=int, default=2016)
    ap.add_argument("--draws", type=int, default=300)
    ap.add_argument("--min-events", type=int, default=15)
    ap.add_argument("--out", default=str(Path("data") / "event_study_index.csv"))
    a = ap.parse_args()

    rows = _retry(lambda db: db.execute(select(Document.published_at, Document.doc_type)
                                        .where(Document.published_at.is_not(None))).all())
    fams = event_days(pd.DataFrame(rows, columns=["date", "doc_type"]))
    print("Jours d'événements :", {k: len(v) for k, v in fams.items()})
    pd.set_option("display.width", 200)
    detail, table = [], []
    for code in a.indices:
        try:
            frame = _retry(lambda db, c=code: load_adjusted_history(db, c))
        except ValueError:
            print(f"{code} : absent de la base (collecter l'indice d'abord)")
            continue
        ar = abnormal_returns({code: frame}, market_adjust=False)
        print(f"\n{code} : {len(frame)} séances, du {pd.to_datetime(frame['session_date']).min().date()} "
              f"au {pd.to_datetime(frame['session_date']).max().date()}")
        for fam, days in fams.items():
            days = days[days.dt.year >= a.from_year]
            ev = pd.DataFrame({"ticker": code, "date": days, "doc_type": fam})
            m = measure(ar, ev)
            if len(m) < a.min_events:
                print(f"  {fam:11} {len(m)} événements mesurables : trop peu")
                continue
            m["periode"] = pd.to_datetime(m["date"]).dt.year.map(lambda y: "<=2022" if y <= 2022 else ">=2023")
            detail.append(m.assign(indice=code))
            for name, g in [(fam, m)] + [(f"{fam} [{k}]", g) for k, g in m.groupby("periode") if len(g) >= a.min_events]:
                table.append({"indice": code, "groupe": name,
                              **summarize(g, placebo(ar, g, n_draws=a.draws if name == fam else min(a.draws, 150)))})
    out = pd.DataFrame(table)
    if len(out):
        print("\n" + out.round(4).to_string(index=False))
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pd.concat(detail).to_csv(a.out, sep=";", index=False)
        print(f"\nDétail : {a.out}")


if __name__ == "__main__":
    main()
