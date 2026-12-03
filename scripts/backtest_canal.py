"""Le canal de régression prédit-il quelque chose ? Test hors échantillon sur toutes les actions de la base.

    python -m scripts.backtest_canal                      # toutes les actions, horizons 60 / 120 / 250 séances
    python -m scripts.backtest_canal --ticker SNTS.SN     # un seul titre
    python -m scripts.backtest_canal --dividendes data/detachements_dividendes.csv   # rendement total (ticker,date,montant)

Lecture : skill > 0 = la droite prolongée prédit mieux que « la valeur ne bouge pas » ; corr_z < 0 = quand le cours est au-dessus
de sa droite il tend à redescendre ; couv_1s proche de 68 % = les bandes ±1σ prolongées sont fiables. Les fenêtres se chevauchent :
n_indep (nombre d'origines indépendantes) est la vraie taille d'échantillon. Sortie détaillée : data/raw/backtest_canal.csv.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.ml.canal import backtest, canal, rendement_total
from app.models import Instrument
from app.pipeline.adjust import load_adjusted_history

HORIZONS = (60, 120, 250)


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ticker")
    p.add_argument("--dividendes", help="CSV ticker,date,montant des détachements de dividende (rendement total)")
    p.add_argument("--sortie", default="../data/raw/backtest_canal.csv")
    a = p.parse_args()
    divs: dict[str, list] = {}
    if a.dividendes:
        for r in csv.DictReader(open(a.dividendes, encoding="utf-8")):
            divs.setdefault(r["ticker"].upper(), []).append((r["date"], float(r["montant"])))
    lignes = []
    with SessionLocal() as db:
        tickers = [a.ticker.upper()] if a.ticker else list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker)))
        for tk in tickers:
            h = load_adjusted_history(db, tk)
            if len(h) < 750:
                print(f"{tk:<10} ignoré : {len(h)} séances (< 750)")
                continue
            v = rendement_total(h["session_date"], h["close"], divs[tk]).to_numpy() if tk in divs else h["close"].to_numpy()
            try:
                c, bt = canal(h["session_date"], v), backtest(h["session_date"], v, HORIZONS)
            except ValueError as err:
                print(f"{tk:<10} ignoré : {err}")
                continue
            lignes.append({"ticker": tk, "annees": round(c["annees"], 1), "r2": round(c["r2"], 3), "pente_pct_an": round(c["pente_pct_an"], 1),
                           "z_actuel": round(c["z"], 2), **{f"{m}_{hz}": (round(bt[hz][m], 3) if m in bt[hz] else None)
                                                            for hz in HORIZONS for m in ("n_indep", "skill", "corr_z", "couv_1s")}})
    if not lignes:
        print("Aucun titre exploitable.")
        return 1
    df = pd.DataFrame(lignes)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(df[["ticker", "annees", "r2", "pente_pct_an", "z_actuel"] + [f"{m}_{hz}" for hz in HORIZONS for m in ("skill", "corr_z", "couv_1s")]].to_string(index=False))
    print("\n=== Synthèse ===")
    for hz in HORIZONS:
        s, c = df[f"skill_{hz}"].dropna(), df[f"corr_z_{hz}"].dropna()
        if len(s):
            print(f"{hz:>3} séances : skill médian {np.median(s):+.2f} | titres où la droite bat « ne bouge pas » : {(s > 0).sum()}/{len(s)} "
                  f"| corr(z, rendement futur) médiane {np.median(c):+.2f} | couverture ±1σ médiane {df[f'couv_1s_{hz}'].dropna().median():.0%} (nominal 68 %)")
    Path(a.sortie).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.sortie, index=False)
    print(f"Détail : {Path(a.sortie).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
