r"""Les actualités, documents et séries BCEAO aident-ils à prévoir ? Compare « avec » et « sans » (étape 5).

    ..\.venv\Scripts\python.exe -m scripts.compare_features --horizon 5 --min-rows 1500
    ..\.venv\Scripts\python.exe -m scripts.compare_features --tickers SNTS.SN SGBC.CI

Pour chaque titre liquide : validation croisée temporelle (gap = horizon) avec les variables techniques seules,
puis avec les variables alternatives en plus, sur exactement les mêmes séances. On affiche le RMSE relatif à la
marche aléatoire (« skill » : > 0 = mieux que « le cours ne bouge pas »). Un gain moyen faible ou instable
signifie que ces variables n'apportent rien de fiable : c'est un résultat valable et on le rapporte tel quel.
"""
from __future__ import annotations

import argparse

import numpy as np
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.features.alternative import ALT_FEATURES, FOCUS_FEATURES, MACRO_FEATURES, alt_features, focus_features, macro_features
from app.features.loader import load_company_docs, load_events, load_macro, load_market_docs, load_market_news
from app.features.technical import ML_FEATURES
from app.ml.train import build_dataset, evaluate
from app.ml.volatility import evaluate_vol
from app.models import Instrument, MarketPrice
from app.pipeline.adjust import load_adjusted_history


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--min-rows", type=int, default=1500, help="séances minimum pour un titre « liquide »")
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--baseline", choices=["hist", "gauss"], default="hist",
                    help="(volatilite) référence à battre : hist = moyenne des 60 dernières amplitudes, gauss = σ·√h·√(2/π)")
    ap.add_argument("--target", choices=["rendement", "volatilite"], default="rendement",
                    help="rendement : sens et taille du mouvement ; volatilite : amplitude |rendement| à h séances")
    ap.add_argument("--set", dest="fset", choices=["alt", "focus", "market"], default="alt",
                    help="alt : toutes les variables texte+macro ; focus : seulement les documents de société (AG, résolutions, avis...) ; market : pour un INDICE (BRVMC, BRVM30) : documents de tout le marché + variables BCEAO")
    a = ap.parse_args()
    cols = {"focus": FOCUS_FEATURES, "market": FOCUS_FEATURES + MACRO_FEATURES}.get(a.fset, ALT_FEATURES)
    results = []
    with SessionLocal() as db:
        market, macro = load_market_news(db), load_macro(db)
        market_docs = load_market_docs(db) if a.fset == "market" else None
        if a.tickers:
            tickers = [t.upper() for t in a.tickers]
        else:
            tickers = list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker)))
            db.commit()
        print(f"{'titre':10} {'lignes':>6} {'skill base':>11} {'skill +alt':>11} {'écart':>8}  séances avec document récent (7 j si focus, 30 j sinon)")
        for t in tickers:
            try:
                frame = load_adjusted_history(db, t)
                if len(frame) < a.min_rows:
                    continue
                if a.fset == "market":
                    extra = focus_features(frame["session_date"], market_docs).merge(
                        macro_features(frame["session_date"], macro), on="session_date", how="left")
                elif a.fset == "focus":
                    extra = focus_features(frame["session_date"], load_company_docs(db, t))
                else:
                    extra = alt_features(frame["session_date"], load_events(db, t), market, macro)
                ds = build_dataset(frame, a.horizon, extra)
                if a.target == "volatilite":
                    base = evaluate_vol(ds, a.horizon, baseline=a.baseline)
                    full = evaluate_vol(ds, a.horizon, features=ML_FEATURES + cols, baseline=a.baseline)
                    base["skill_vs_naive"], full["skill_vs_naive"] = base["skill"], full["skill"]
                else:
                    base = evaluate(ds, a.horizon)
                    full = evaluate(ds, a.horizon, features=ML_FEATURES + cols)
            except Exception as err:  # noqa: BLE001
                print(f"{t:10} ignoré : {str(err)[:80]}")
                continue
            cover = float((ds["doc_n_7"] > 0).mean()) if a.fset in ("focus", "market") else \
                float(((ds["news_n_30"].fillna(0) + ds["doc_n_30"].fillna(0)) > 0).mean())
            results.append((t, base["n_obs"], base["skill_vs_naive"], full["skill_vs_naive"]))
            print(f"{t:10} {base['n_obs']:6d} {base['skill_vs_naive']:+11.3f} {full['skill_vs_naive']:+11.3f} "
                  f"{full['skill_vs_naive'] - base['skill_vs_naive']:+8.3f}  {cover:6.0%}", flush=True)
    if results:
        d = np.array([r[3] - r[2] for r in results])
        print(f"\n{len(results)} titres | écart moyen {d.mean():+.4f} | médian {np.median(d):+.4f} | "
              f"améliorés {int((d > 0).sum())}/{len(d)} | skill moyen base {np.mean([r[2] for r in results]):+.3f} "
              f"→ avec alt {np.mean([r[3] for r in results]):+.3f}")


if __name__ == "__main__":
    main()
