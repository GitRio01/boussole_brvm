r"""Les 7 familles de variables demandées donnent-elles un XGBoost qui bat « le cours ne bouge pas » ?

    ..\.venv\Scripts\python.exe -m scripts.compare_user_features --horizon 5 --min-rows 1500
    ..\.venv\Scripts\python.exe -m scripts.compare_user_features --horizon 5 --index BRVM30

Familles : rendements passés, volume, RSI, MACD, moyennes mobiles, volatilité, indices de marché.
Trois jeux évalués sur exactement les mêmes séances (validation croisée temporelle, gap = horizon) :
  A. modèle actuel (14 variables techniques)  B. les 6 premières familles (sans indice)  C. les 7 familles (avec indice).
Colonne « skill » : > 0 = fait moins d'erreur que « le cours ne bouge pas » ; « t » : significativité (seuil retenu : 2,5).
"""
from __future__ import annotations

import argparse

import numpy as np
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.features.market_index import INDEX_FEATURES, USER_BASE, USER_FEATURES, add_relative, index_features
from app.features.technical import ML_FEATURES
from app.ml.train import T_MIN, build_dataset, evaluate
from app.models import Instrument
from app.pipeline.adjust import load_adjusted_history


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--min-rows", type=int, default=1500)
    ap.add_argument("--index", default="BRVMC", help="indice de marché utilisé (BRVMC ou BRVM30)")
    ap.add_argument("--tickers", nargs="*")
    a = ap.parse_args()
    rows = []
    with SessionLocal() as db:
        idx_frame = load_adjusted_history(db, a.index)
        print(f"Indice {a.index} : {len(idx_frame)} séances ({idx_frame['session_date'].min()} -> {idx_frame['session_date'].max()})")
        if a.tickers:
            tickers = [t.upper() for t in a.tickers]
        else:
            tickers = list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker)))
            db.commit()
        print(f"{'titre':10} {'lignes':>6} | {'A actuel':>9} {'t':>6} | {'B sans idx':>10} {'t':>6} | {'C avec idx':>10} {'t':>6}")
        for t in tickers:
            try:
                frame = load_adjusted_history(db, t)
                if len(frame) < a.min_rows:
                    continue
                extra = index_features(frame["session_date"], idx_frame)
                ds = add_relative(build_dataset(frame, a.horizon, extra))
                ra = evaluate(ds, a.horizon)
                rb = evaluate(ds, a.horizon, features=USER_BASE)
                rc = evaluate(ds, a.horizon, features=USER_FEATURES)
            except Exception as err:  # noqa: BLE001
                print(f"{t:10} ignoré : {str(err)[:80]}")
                continue
            rows.append((t, ra, rb, rc))
            print(f"{t:10} {ra['n_obs']:6d} | {ra['skill_vs_naive']:+9.3f} {ra['t_vs_naive']:+6.1f} | "
                  f"{rb['skill_vs_naive']:+10.3f} {rb['t_vs_naive']:+6.1f} | {rc['skill_vs_naive']:+10.3f} {rc['t_vs_naive']:+6.1f}", flush=True)
    if not rows:
        return
    print(f"\n{len(rows)} titres, horizon {a.horizon} séances, indice {a.index}")
    for label, k in (("A modèle actuel (14 var.)", 1), ("B 6 familles sans indice", 2), ("C 7 familles avec indice", 3)):
        s = np.array([r[k]["skill_vs_naive"] for r in rows])
        tt = np.array([r[k]["t_vs_naive"] for r in rows])
        print(f"{label:28} skill moyen {s.mean():+.4f} | médian {np.median(s):+.4f} | skill>0 : {int((s > 0).sum())}/{len(s)} "
              f"| significatifs (t>{T_MIN}) : {int(((s > 0) & (tt > T_MIN)).sum())}/{len(s)}")
    d = np.array([r[3]["skill_vs_naive"] - r[2]["skill_vs_naive"] for r in rows])
    print(f"Apport des indices (C - B) : moyen {d.mean():+.4f} | médian {np.median(d):+.4f} | améliorés {int((d > 0).sum())}/{len(d)}")


if __name__ == "__main__":
    main()
