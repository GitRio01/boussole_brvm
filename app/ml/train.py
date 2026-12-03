"""Entraînement d'un modèle de prévision à J+h pour UN titre — version corrigée.

Défauts du socle de départ corrigés ici (ce sont les erreurs classiques qui produisent des
prévisions « artificiellement bonnes ») :

  1. CIBLE : le modèle prédisait le COURS futur en FCFA à partir de moyennes mobiles en FCFA. Un
     arbre de décision ne sait pas sortir de la plage de prix vue à l'entraînement : dès que le
     cours dépasse son ancien maximum, la prévision reste « collée » en dessous. On prédit
     maintenant le RENDEMENT LOGARITHMIQUE à h séances, puis on le convertit en prix.
  2. FUITE D'INFORMATION : `TimeSeriesSplit` sans `gap`. La cible de la dernière ligne
     d'apprentissage (cours à t+h) chevauche les premières lignes de test. On impose `gap=horizon`.
  3. AUCUNE RÉFÉRENCE : une MAE seule ne dit rien. On compare à deux baselines : « le cours ne
     bouge pas » (marche aléatoire) et « dérive moyenne historique ». Si le modèle ne bat pas la
     marche aléatoire, on le dit et on la retient comme modèle final (c'est fréquent sur la BRVM).
  4. INTERVALLE : aucune incertitude n'était fournie. On calibre un intervalle à 90 % sur les
     erreurs HORS ÉCHANTILLON de la validation croisée, puis on vérifie sa couverture réelle sur
     le dernier pli avec des quantiles issus des plis précédents.
  5. HYPERPARAMÈTRES : arbres peu profonds, fort pas de régularisation et `min_child_weight` élevé,
     adaptés au faible nombre de séances et à la faible liquidité de la BRVM.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import TimeSeriesSplit
from xgboost import XGBRegressor

from app.config import settings
from app.models import utcnow
from app.features.technical import ML_FEATURES, add_technical_indicators

log = logging.getLogger(__name__)
INTERVAL = (0.05, 0.95)  # intervalle de confiance à 90 %
MODEL_NAMES = ("xgboost", "naive")


# Un modèle ML n'est retenu que s'il bat « le cours ne bouge pas » ET que l'écart est significatif (test t apparié sur des
# erreurs non chevauchantes). Seuil 2,5 plutôt que 1,96 : on teste ~50 titres, quelques « victoires » viennent du hasard.
T_MIN = 2.5


def usable_features(dataset: pd.DataFrame) -> list[str]:
    """Variables techniques disponibles : écarte celles qui sont vides partout (ex. volume_ratio_20 d'un indice sans volume)."""
    return [c for c in ML_FEATURES if c in dataset.columns and dataset[c].notna().any()]


def paired_t(err_naive: np.ndarray, err_model: np.ndarray, horizon: int) -> float:
    """Test t apparié des erreurs quadratiques (naïf − modèle), une origine sur `horizon` pour éviter les chevauchements.
    t > 0 : le modèle fait moins d'erreur que le naïf."""
    d = (err_naive ** 2 - err_model ** 2)[::max(horizon, 1)]
    if len(d) < 10 or d.std(ddof=1) == 0:
        return 0.0
    return float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))))


def make_xgb() -> XGBRegressor:
    """Modèle volontairement petit et très régularisé (voir point 5 ci-dessus)."""
    return XGBRegressor(
        n_estimators=150, max_depth=2, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8,
        min_child_weight=10, reg_lambda=5.0, reg_alpha=0.5, random_state=42, n_jobs=1,
        objective="reg:squarederror",
    )


def build_dataset(frame: pd.DataFrame, horizon: int, extra: pd.DataFrame | None = None) -> pd.DataFrame:
    """Calcule les variables et la cible `target` = log(cours[t+h] / cours[t]) pour un seul titre.

    `extra` : variables alternatives (actualités, macro ; app/features/alternative.py) jointes sur session_date.
    """
    df = add_technical_indicators(frame.drop(columns=["ticker"], errors="ignore"))
    if extra is not None:
        extra = extra.assign(session_date=pd.to_datetime(extra["session_date"]).astype("datetime64[ns]"))
        df["session_date"] = pd.to_datetime(df["session_date"]).astype("datetime64[ns]")
        df = df.merge(extra, on="session_date", how="left")
    df["target"] = np.log(df["close"].shift(-horizon) / df["close"])
    return df


def price_metrics(close: np.ndarray, actual_ret: np.ndarray, pred_ret: np.ndarray) -> dict[str, float]:
    """MAE / RMSE / MAPE exprimés en FCFA (échelle du cours), plus la précision directionnelle."""
    actual = close * np.exp(actual_ret)
    pred = close * np.exp(pred_ret)
    return {
        "mae": float(mean_absolute_error(actual, pred)),
        "rmse": float(np.sqrt(mean_squared_error(actual, pred))),
        "mape": float(np.mean(np.abs((actual - pred) / actual)) * 100),
        "directional_accuracy": float(np.mean(np.sign(pred_ret) == np.sign(actual_ret))),
    }


def evaluate(dataset: pd.DataFrame, horizon: int, n_splits: int = 5, features: list[str] | None = None) -> dict:
    """Validation croisée temporelle (walk-forward) avec `gap=horizon`. Compare les 3 approches.

    `features` : colonnes utilisées par le modèle (défaut ML_FEATURES). Les lignes sont filtrées sur les variables
    techniques de base seulement : les variables alternatives peuvent être NaN (XGBoost les gère), ce qui garantit
    que « avec » et « sans » variables alternatives sont évalués sur exactement les mêmes séances.
    """
    base_cols = usable_features(dataset)
    features = features or base_cols
    data = dataset.dropna(subset=base_cols + ["target"]).reset_index(drop=True)
    X, y, close = data[features], data["target"].to_numpy(), data["close"].to_numpy()

    oof = {"xgboost": [], "naive": [], "drift": []}
    idx_all, fold_of = [], []
    for k, (tr, te) in enumerate(TimeSeriesSplit(n_splits=n_splits, gap=horizon).split(X)):
        model = make_xgb().fit(X.iloc[tr], y[tr])
        oof["xgboost"].append(model.predict(X.iloc[te]))
        oof["naive"].append(np.zeros(len(te)))                       # « le cours ne bouge pas »
        oof["drift"].append(np.full(len(te), y[tr].mean()))          # « rendement moyen du passé »
        idx_all.append(te)
        fold_of.append(np.full(len(te), k))
    idx = np.concatenate(idx_all)
    folds = np.concatenate(fold_of)
    preds = {name: np.concatenate(v) for name, v in oof.items()}

    metrics = {name: price_metrics(close[idx], y[idx], p) for name, p in preds.items()}
    skill = 1 - metrics["xgboost"]["rmse"] / metrics["naive"]["rmse"]  # > 0 : bat la marche aléatoire
    t_stat = paired_t(y[idx] - preds["naive"], y[idx] - preds["xgboost"], horizon)

    # Calibration de l'intervalle sur les résidus (erreurs hors échantillon) de chaque modèle.
    resid = {name: y[idx] - preds[name] for name in ("xgboost", "naive")}
    q = {name: (float(np.quantile(r, INTERVAL[0])), float(np.quantile(r, INTERVAL[1]))) for name, r in resid.items()}

    # Couverture honnête : quantiles estimés sur les plis 0..n-2, testés sur le dernier pli.
    last = folds == folds.max()
    coverage = {}
    if (~last).sum() > 30 and last.sum() > 0:
        for name in ("xgboost", "naive"):
            lo, hi = np.quantile(resid[name][~last], INTERVAL[0]), np.quantile(resid[name][~last], INTERVAL[1])
            coverage[name] = float(np.mean((resid[name][last] >= lo) & (resid[name][last] <= hi)))
    return {"metrics": metrics, "skill_vs_naive": float(skill), "t_vs_naive": t_stat, "features": features, "interval_q": q,
            "interval_coverage_last_fold": coverage, "n_obs": int(len(data)),
            "cv_start": str(data["session_date"].iloc[idx.min()].date())}


def train_model(frame: pd.DataFrame, ticker: str, horizon: int,
                output_dir: str | Path | None = None) -> tuple[Path, dict]:
    """Évalue, choisit le modèle final, l'entraîne sur tout l'historique et sauvegarde l'artefact."""
    if "ticker" in frame.columns and frame["ticker"].nunique() > 1:
        raise ValueError("train_model attend les cours d'UN seul titre.")
    dataset = build_dataset(frame, horizon)
    base_cols = usable_features(dataset)
    usable = dataset.dropna(subset=base_cols + ["target"])
    if len(usable) < settings.min_training_rows:
        raise ValueError(
            f"Historique exploitable insuffisant pour {ticker} : {len(usable)} lignes "
            f"(minimum {settings.min_training_rows}). Les titres récemment cotés ou très peu échangés "
            "ne se prêtent pas à un modèle ML.")
    report = evaluate(dataset, horizon)

    # Choix honnête : le modèle ML n'est retenu que s'il bat la marche aléatoire hors échantillon, de façon significative.
    chosen = "xgboost" if report["skill_vs_naive"] > 0 and report["t_vs_naive"] > T_MIN else "naive"
    model = make_xgb().fit(usable[base_cols], usable["target"]) if chosen == "xgboost" else None

    out = Path(output_dir) if output_dir else settings.model_path
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{ticker.upper()}_h{horizon}.joblib"
    q_lo, q_hi = report["interval_q"][chosen]
    artifact = {
        "ticker": ticker.upper(), "horizon": horizon, "model_name": chosen, "model": model,
        "features": base_cols, "residual_q_low": q_lo, "residual_q_high": q_hi,
        "report": report, "trained_at": utcnow().isoformat(timespec="seconds"),
        "last_train_date": str(usable["session_date"].iloc[-1].date()),
    }
    joblib.dump(artifact, path)
    summary = {"model_name": chosen, "skill_vs_naive": report["skill_vs_naive"], "t_vs_naive": report["t_vs_naive"],
               "metrics": report["metrics"], "coverage": report["interval_coverage_last_fold"],
               "n_obs": report["n_obs"]}
    log.info("Modèle %s sauvegardé : %s | retenu = %s | skill = %+.3f", ticker, path.name, chosen,
             report["skill_vs_naive"])
    return path, summary


def main() -> None:  # pragma: no cover - interface en ligne de commande
    from app.config import setup_logging
    from app.database import SessionLocal
    from app.models import Instrument, ModelRun
    from app.pipeline.adjust import load_adjusted_history
    from sqlalchemy import select

    setup_logging()
    p = argparse.ArgumentParser(description="Entraîne un modèle de prévision pour un titre.")
    p.add_argument("--ticker", required=True, help="ex. SNTS.SN")
    p.add_argument("--horizon", type=int, default=5, help="séances (5 ≈ une semaine)")
    a = p.parse_args()

    with SessionLocal() as db:
        inst = db.scalar(select(Instrument).where(Instrument.ticker == a.ticker.upper()))
        if not inst:
            raise SystemExit(f"Titre inconnu : {a.ticker}. Importez d'abord les données (scripts.import_history).")
        frame = load_adjusted_history(db, inst.ticker)  # cours ajustés des fractionnements
        path, s = train_model(frame, inst.ticker, a.horizon)
        m = s["metrics"][s["model_name"]]
        db.add(ModelRun(ticker=inst.ticker, horizon=a.horizon, model_name=s["model_name"],
                        artifact_path=str(path), n_train=s["n_obs"], mae=m["mae"], rmse=m["rmse"],
                        mape=m["mape"], skill_vs_naive=s["skill_vs_naive"]))
        db.commit()
    print(f"Artefact : {path}")
    print(f"Modèle retenu : {s['model_name']}  (skill vs marche aléatoire = {s['skill_vs_naive']:+.3f})")
    for name, met in s["metrics"].items():
        print(f"  {name:8s} MAE={met['mae']:.2f}  RMSE={met['rmse']:.2f}  MAPE={met['mape']:.2f}%  "
              f"direction={met['directional_accuracy']:.1%}")
    if s["coverage"]:
        print("  couverture réelle de l'intervalle à 90 % (dernier pli) :",
              {k: f"{v:.0%}" for k, v in s["coverage"].items()})


if __name__ == "__main__":
    main()
