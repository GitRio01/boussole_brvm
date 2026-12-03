r"""Entraîne les modèles de prévision de tous les titres liquides (et des indices) pour que l'API /predict fonctionne.

    ..\.venv\Scripts\python.exe -m scripts.train_all                 # tous, horizon 5
    ..\.venv\Scripts\python.exe -m scripts.train_all --horizon 20    # un mois
    ..\.venv\Scripts\python.exe -m scripts.train_all --tickers SNTS.SN BRVMC

Pour chaque titre, le modèle ML n'est retenu que s'il bat « le cours ne bouge pas » hors échantillon ; sinon la valeur
centrale est le dernier cours, avec un intervalle à 90 % calibré sur les erreurs réelles. Un tableau récapitule tout.
À relancer après chaque collecte importante (par exemple chaque week-end).
"""
from __future__ import annotations

import argparse
import time

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app import models  # noqa: F401
from app.config import setup_logging
from app.database import SessionLocal
from app.ml.train import train_model
from app.models import Instrument, ModelRun
from app.pipeline.adjust import load_adjusted_history


def _retry(fn, tries: int = 3):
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
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--tickers", nargs="*")
    a = ap.parse_args()
    tickers = [t.upper() for t in a.tickers] if a.tickers else _retry(
        lambda db: list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type.in_(("action", "indice")))
                                   .order_by(Instrument.ticker))))
    print(f"{'titre':10} {'retenu':8} {'skill':>7} {'t':>6} {'couv. 90 %':>10}  remarque")
    n_ok = n_skip = 0
    for t in tickers:
        try:
            frame = _retry(lambda db, t=t: load_adjusted_history(db, t))
            path, s = train_model(frame, t, a.horizon)
            _retry(lambda db, t=t, path=path, s=s: db.add(ModelRun(
                ticker=t, horizon=a.horizon, model_name=s["model_name"], artifact_path=str(path), n_train=s["n_obs"],
                mae=s["metrics"][s["model_name"]]["mae"], rmse=s["metrics"][s["model_name"]]["rmse"],
                mape=s["metrics"][s["model_name"]]["mape"], skill_vs_naive=s["skill_vs_naive"])))
            cov = s["coverage"].get(s["model_name"])
            print(f"{t:10} {s['model_name']:8} {s['skill_vs_naive']:+7.3f} {s['t_vs_naive']:+6.1f} {('%.0f%%' % (100 * cov)) if cov is not None else '-':>10}")
            n_ok += 1
        except Exception as err:  # noqa: BLE001 - un titre en échec ne doit pas arrêter les autres
            print(f"{t:10} {'ignoré':8} {'':>7} {'':>6} {'':>10}  {str(err)[:90]}")
            n_skip += 1
    print(f"\n{n_ok} modèles entraînés, {n_skip} ignorés (historique trop court ou trop peu échangé).")


if __name__ == "__main__":
    main()
