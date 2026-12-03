"""Canal de régression (description de la tendance) et cône d'incertitude calibré d'un titre."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.ml.canal import HORIZONS_CONE, backtest, backtest_cone, canal, cone, meilleure_methode, serie_canal
from app.pipeline.adjust import load_adjusted_history
from app.routers.stocks import get_instrument_or_404

router = APIRouter(tags=["Canal"])
_CACHE: dict[tuple, dict] = {}          # le backtest coûte quelques secondes : une fois par (titre, dernière séance)
COUV_MIN, COUV_MAX = 0.70, 0.90         # en dehors, l'intervalle à 80 % est déclaré peu fiable
AVERTISSEMENT = ("Le canal décrit l'historique du cours ; il ne prédit pas. Mesuré hors échantillon sur la Bourse régionale, "
                 "la droite prolongée fait moins bien que « le cours ne bouge pas » et la position dans le canal n'annonce pas le rendement futur.")


@router.get("/canal/{ticker}")
def canal_titre(ticker: str, scenario: bool = Query(False, description="ajoute la prolongation de tendance à 12 mois (scénario, pas une prévision)"),
                db: Session = Depends(get_db)):
    inst = get_instrument_or_404(db, ticker)
    h = load_adjusted_history(db, inst.ticker)
    h = h[h["close"] > 0]
    if len(h) < 750:
        raise HTTPException(422, f"Historique trop court pour un canal ({len(h)} séances, minimum 750).")
    h = h.reset_index(drop=True)
    dates, vals = h["session_date"], h["close"].to_numpy()
    cle = (inst.ticker, str(dates.iloc[-1]), len(h))
    if cle not in _CACHE:
        bt_canal = backtest(dates, vals)
        bt_cone = backtest_cone(dates, vals)
        _CACHE[cle] = {"bt_canal": bt_canal, "bt_cone": bt_cone, "methode": meilleure_methode(bt_cone)}
    c = _CACHE[cle]
    methode, couv = c["methode"]
    stats = canal(dates, vals)
    pas = max(1, len(vals) // 1500)
    couv_h = {hh: x for hh, x in c["bt_cone"][methode].items() if "couv" in x}
    fiable = couv is not None and COUV_MIN <= couv <= COUV_MAX
    return {
        "ticker": inst.ticker, "serie": serie_canal(dates, vals, pas=pas),
        "stats": {k: stats[k] for k in ("pente_pct_an", "r2", "sigma", "z", "annees", "n")} | {"dernier": stats["dernier"]},
        "niveaux_actuels": stats["fin"],
        "scenario_tendance": stats["futur"] if scenario else None,
        "cone": {"methode": methode, "niveau": 0.80, "points": cone(dates, vals, HORIZONS_CONE, methode),
                 "couverture_mesuree": couv, "fiable": fiable,
                 "par_horizon": [{"h": hh, "couverture": x["couv"], "n_indep": x["n_indep"]} for hh, x in sorted(couv_h.items())]},
        "backtest_canal": {str(hh): {k: (None if isinstance(x.get(k), float) and np.isnan(x[k]) else x.get(k)) for k in ("n", "n_indep", "skill", "corr_z", "couv_1s")}
                           for hh, x in c["bt_canal"].items()},
        "avertissement": AVERTISSEMENT,
    }
