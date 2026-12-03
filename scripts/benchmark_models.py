r"""XGBoost et Prophet battent-ils « le cours ne bouge pas » ? (étape 5)

    ..\.venv\Scripts\python.exe -m scripts.benchmark_models --top 8
    ..\.venv\Scripts\python.exe -m scripts.benchmark_models --tickers SNTS.SN SGBC.CI --models xgboost prophet
    ..\.venv\Scripts\python.exe -m scripts.benchmark_models --top 8 --step 40      # plus rapide

Prérequis pour Prophet :  ..\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
Un modèle non installé est signalé et ignoré.

Lecture : « skill » = 1 − RMSE(modèle) / RMSE(marche aléatoire) ; > 0 = mieux que « le cours ne bouge pas ».
« t » = test t apparié des erreurs quadratiques (t > 1,96 : meilleur de façon significative ; t < −1,96 : pire).
Résultats aussi écrits dans data\benchmark_models.csv.
"""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.config import setup_logging
from app.database import SessionLocal
from app.ml.benchmark import MODELS, run_benchmark
from app.models import Instrument, MarketPrice
from app.pipeline.adjust import load_adjusted_history


def load_history(ticker: str, tries: int = 3):
    """Charge l'historique dans une session COURTE, fermée avant le calcul : Supabase coupe les connexions
    inactives, et un benchmark dure de longues minutes."""
    for attempt in range(1, tries + 1):
        try:
            with SessionLocal() as db:
                frame = load_adjusted_history(db, ticker)
                db.commit()
                return frame
        except DBAPIError:
            if attempt == tries:
                raise
            time.sleep(2 * attempt)


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--step", type=int, default=20, help="une origine notée toutes les N séances (>= horizon)")
    ap.add_argument("--models", nargs="+", default=list(MODELS), choices=MODELS)
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--top", type=int, default=8, help="sans --tickers : les N titres avec le plus d'historique")
    ap.add_argument("--out", default=str(Path("data") / "benchmark_models.csv"))
    a = ap.parse_args()
    names = ["drift"] + a.models
    rows = []
    if a.tickers:
        tickers = [t.upper() for t in a.tickers]
    else:
        with SessionLocal() as db:
            q = (select(Instrument.ticker).join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                 .where(Instrument.instrument_type == "action").group_by(Instrument.ticker)
                 .order_by(func.count().desc()).limit(a.top))
            tickers = list(db.scalars(q))
            db.commit()
    print(f"Horizon {a.horizon} séances | une origine toutes les {a.step} séances | modèles : {', '.join(a.models)}")
    print(f"{'titre':10} {'origines':>8}  " + "  ".join(f"{n:>14}" for n in names))
    for t in tickers:
        try:
            res = run_benchmark(load_history(t), a.horizon, tuple(a.models), step=a.step)
        except Exception as err:  # noqa: BLE001
            print(f"{t:10} ignoré : {str(err)[:80]}")
            continue
        cells = []
        for n in names:
            r = res["results"].get(n, {})
            cells.append(f"{r['skill']:+.3f} (t{r['t']:+.1f})" if "skill" in r else r.get("erreur", "—")[:14])
            rows.append({"ticker": t, "modele": n, "skill": r.get("skill"), "t": r.get("t"),
                         "n_origines": res["n_origins"], "erreur": r.get("erreur")})
        print(f"{t:10} {res['n_origins']:8d}  " + "  ".join(f"{c:>14}" for c in cells), flush=True)
    print("\nRésumé par modèle (sur les titres évalués) :")
    for n in names:
        v = [r for r in rows if r["modele"] == n and r["skill"] is not None]
        if v:
            sk = np.array([r["skill"] for r in v])
            sig = sum(1 for r in v if r["t"] > 1.96)
            print(f"  {n:9} skill moyen {sk.mean():+.3f} | médian {np.median(sk):+.3f} | > 0 sur {int((sk > 0).sum())}/{len(sk)} "
                  f"| significativement meilleur que la marche aléatoire : {sig}/{len(sk)}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["ticker", "modele", "skill", "t", "n_origines", "erreur"], delimiter=";")
        w.writeheader()
        w.writerows(rows)
    print(f"\nDétail : {out}")


if __name__ == "__main__":
    main()
