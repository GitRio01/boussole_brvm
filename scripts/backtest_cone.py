r"""Le cône d'incertitude à 80 % est-il fiable ? Couverture hors échantillon sur toutes les actions (deux méthodes).

    ..\.venv\Scripts\python.exe -m scripts.backtest_cone
    ..\.venv\Scripts\python.exe -m scripts.backtest_cone --ticker SNTS.SN

couv doit être proche de 80 % (nominal). « volatilite » = variations historiques à h séances rapportées à la volatilité du moment ;
« empirique » = variations historiques brutes. Détail : data/raw/backtest_cone.csv.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.ml.canal import HORIZONS_CONE, backtest_cone
from app.models import Instrument
from app.pipeline.adjust import load_adjusted_history


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ticker")
    p.add_argument("--sortie", default="../data/raw/backtest_cone.csv")
    a = p.parse_args()
    lignes = []
    with SessionLocal() as db:
        tickers = [a.ticker.upper()] if a.ticker else list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker)))
        for tk in tickers:
            h = load_adjusted_history(db, tk)
            h = h[h["close"] > 0]
            if len(h) < 750:
                print(f"{tk:<10} ignoré : {len(h)} séances (< 750)")
                continue
            bt = backtest_cone(h["session_date"], h["close"].to_numpy())
            for m, par_h in bt.items():
                for hz, x in par_h.items():
                    if "couv" in x:
                        lignes.append({"ticker": tk, "methode": m, "h": hz, **{k: round(x[k], 3) for k in ("couv", "largeur")}, "n_indep": x["n_indep"]})
    if not lignes:
        print("Aucun titre exploitable.")
        return 1
    df = pd.DataFrame(lignes)
    print("=== Couverture de l'intervalle à 80 % (médiane sur les titres ; part des titres entre 70 % et 90 %) ===")
    for (m, hz), g in df.groupby(["methode", "h"]):
        print(f"{m:<11} {hz:>3} séances : couv médiane {g.couv.median():.0%} | dans [70 %, 90 %] : {((g.couv >= .7) & (g.couv <= .9)).mean():.0%} "
              f"| demi-largeur médiane {np.expm1(g.largeur.median()):.0%} | titres {len(g)}")
    Path(a.sortie).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.sortie, index=False)
    print(f"Détail : {Path(a.sortie).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
