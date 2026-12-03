"""Fusionne l'historique Sika Finance (OHLCV) et les exports Richbourse (clôture depuis 1998).

    python -m scripts.merge_sources
    python -m scripts.merge_sources --richbourse ..\\brvm_1980_2026 --output ..\\data\\raw\\brvm_historique_fusionne.csv

Constat (analyse des deux sources) : Sika n'ajuste PAS toujours les opérations sur titres. Exemples : ONTBF
(fractionnement 2 pour 1 de févr. 2018) et PALC (nov. 2017) apparaissent chez Sika comme une chute de 50 %,
et BOAN/BOAM/BOAC portent des paliers dus à des opérations sur capital. Le « Cours Ajusté » de Richbourse
traite ces événements de façon homogène : il sert donc de BASE DE PRIX.

Règles :
  * Séances présentes chez Richbourse : close = Cours Ajusté Richbourse ; open/high/low = ceux de Sika
    multipliés par (Cours Ajusté / close Sika) de la même séance (les proportions intrajournalières sont
    conservées). Volume = Volume Ajusté Richbourse (les volumes Sika sont bruts pour certains titres,
    ajustés pour d'autres).
  * Séances Richbourse sans Sika (avant 2007 surtout) : close ajusté tel quel ; open/high/low vides.
  * Séances Sika sans Richbourse : ligne Sika recalée avec le facteur de la séance commune la plus proche.
  * Titres sans export Richbourse et indices : Sika tel quel.
  * Le close Sika d'origine est conservé (colonne close_sika) pour traçabilité. Rien n'est interpolé.
La série fusionnée est ajustée : ne PAS y réappliquer corporate_actions (import avec --replace).
Sortie : CSV fusionné + rapport par titre (accord, paliers de facteur, sauts avant/après).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import PROJECT_ROOT
from app.pipeline.adjust import detect_jump_candidates

RICH_COLS = {"Date": "session_date", "Cours Ajuste": "r_close", "Volume Ajuste Total": "r_volume"}
AGREE_TOL = 0.005      # 0,5 % : deux clôtures « concordent »
K_WARN = 0.02          # facteur de recalage à plus de 2 % de 1 : les deux sources n'ajustent pas pareil


def read_richbourse(path: Path) -> pd.DataFrame:
    """Export Richbourse -> session_date, r_close (ajusté), r_volume (ajusté)."""
    raw = pd.read_csv(path, encoding="utf-8-sig")
    missing = [c for c in RICH_COLS if c not in raw.columns]
    if missing:
        raise ValueError(f"{path.name} : colonnes absentes {missing} (export Richbourse attendu)")
    df = raw[list(RICH_COLS)].rename(columns=RICH_COLS)
    df["session_date"] = pd.to_datetime(df["session_date"], errors="coerce")
    for c in ("r_close", "r_volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["session_date", "r_close"])
    df = df[df["r_close"] > 0].drop_duplicates("session_date", keep="last")
    return df.sort_values("session_date").reset_index(drop=True)


def factor_steps(factor: pd.Series, min_run: int = 15) -> list[tuple[str, float, int]]:
    """Paliers du facteur de recalage (plages d'au moins `min_run` séances au même facteur arrondi à 2 décimales)."""
    f = factor.round(2)
    run = (f != f.shift()).cumsum()
    g = f.groupby(run).agg(["first", "size"])
    first_dates = factor.index.to_series().groupby(run).first()
    return [(str(first_dates[i].date()), float(r["first"]), int(r["size"])) for i, r in g.iterrows() if r["size"] >= min_run]


def merge_one(sika: pd.DataFrame, rich: pd.DataFrame, ticker: str) -> tuple[pd.DataFrame, dict]:
    """Fusionne un titre. `sika` : session_date, open, high, low, close, volume. `rich` : read_richbourse()."""
    s = sika.sort_values("session_date").drop_duplicates("session_date", keep="last").copy()
    s["close_sika"] = s["close"]
    both = s.merge(rich, on="session_date", how="inner")
    info = {"ticker": ticker, "n_sika": len(s), "n_richbourse": len(rich), "n_communes": len(both)}

    # Facteur de recalage de chaque séance commune : ramène le close Sika au Cours Ajusté Richbourse.
    both["facteur"] = both["r_close"] / both["close"]
    info["accord_cloture"] = float(((both["facteur"] - 1).abs() < AGREE_TOL).mean()) if len(both) else np.nan
    if len(both):
        steps = factor_steps(both.set_index("session_date")["facteur"])
        info["paliers_facteur"] = "; ".join(f"{d}:x{f:g}" for d, f, _ in steps if abs(f - 1) > 0.02) or ""
        info["facteur_max_ecart"] = float((both["facteur"] - 1).abs().max())

    # --- 1) séances Sika : recalage (facteur exact si séance commune, sinon séance commune la plus proche)
    fac = both[["session_date", "facteur"]].sort_values("session_date")
    s = pd.merge_asof(s.sort_values("session_date"), fac, on="session_date", direction="nearest") if len(fac) else s.assign(facteur=1.0)
    exact = s["session_date"].map(both.set_index("session_date")["facteur"]) if len(both) else pd.Series(np.nan, index=s.index)
    s["facteur"] = exact.fillna(s["facteur"])
    for c in ("open", "high", "low", "close"):
        s[c] = (s[c] * s["facteur"]).round(2)
    s = s.merge(rich[["session_date", "r_volume", "r_close"]], on="session_date", how="left")
    s["close"] = s["r_close"].fillna(s["close"])               # clôture = Cours Ajusté Richbourse quand disponible
    s["volume"] = s["r_volume"].fillna(s["volume"])
    s["source"] = np.where(s["r_close"].notna(), "sika+richbourse", "sika")

    # --- 2) séances Richbourse seul : clôture ajustée telle quelle
    only_r = rich[~rich["session_date"].isin(s["session_date"])].copy()
    only_r["close"], only_r["volume"], only_r["source"] = only_r["r_close"], only_r["r_volume"], "richbourse"
    cols = ["session_date", "open", "high", "low", "close", "volume", "source", "close_sika", "facteur"]
    for c in cols:
        if c not in only_r.columns:
            only_r[c] = np.nan
    out = pd.concat([s[cols], only_r[cols]], ignore_index=True).sort_values("session_date").reset_index(drop=True)
    out.insert(0, "ticker", ticker)

    # --- diagnostics : sauts avant (Sika brut) / après (série fusionnée)
    info.update(debut=out["session_date"].min().date(), fin=out["session_date"].max().date(), n_fusion=len(out),
                n_richbourse_seul=len(only_r))
    info["sauts_sika_brut"] = len(detect_jump_candidates(sika[["session_date", "close"]].dropna()))
    info["sauts_fusion"] = len(detect_jump_candidates(out[["session_date", "close"]].dropna()))
    # « recalé » = vrai palier durable (>= 15 séances) ; un écart sur une séance isolée ne compte pas.
    info["recale"] = bool(info.get("paliers_facteur"))
    return out, info


def main() -> None:
    root = PROJECT_ROOT.parent
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sika", default=str(root / "data" / "raw" / "brvm_historique_sika.csv"))
    p.add_argument("--richbourse", default=str(root / "brvm_1980_2026"), help="dossier des exports Richbourse")
    p.add_argument("--output", default=str(root / "data" / "raw" / "brvm_historique_fusionne.csv"))
    p.add_argument("--report", default=str(root / "data" / "raw" / "rapport_fusion.csv"))
    a = p.parse_args()

    sika_all = pd.read_csv(a.sika, parse_dates=["date_parsed"])
    sika_all = sika_all.rename(columns={"date_parsed": "session_date", "Open": "open", "High": "high",
                                        "Low": "low", "Close": "close", "Volume": "volume"})
    by_code = {t.split(".")[0].upper(): t for t in sika_all["ticker"].unique()}

    rich_files = {}
    for f in sorted(Path(a.richbourse).glob("*.csv")):
        m = re.search(r"\(([A-Za-z0-9]+)\)", f.stem)
        if m:
            rich_files[m.group(1).upper()] = f
        else:
            print(f"Ignoré (pas de code entre parenthèses) : {f.name}")

    frames, infos = [], []
    for ticker in sorted(sika_all["ticker"].unique(), key=str.upper):
        code = ticker.split(".")[0].upper()
        s = sika_all[sika_all["ticker"] == ticker][["session_date", "open", "high", "low", "close", "volume"]]
        if code in rich_files and ticker.upper() == by_code[code].upper():
            out, info = merge_one(s, read_richbourse(rich_files[code]), ticker)
        else:  # indice, ou titre sans export Richbourse : Sika seul
            out = s.assign(ticker=ticker, source="sika", close_sika=s["close"], facteur=np.nan)
            info = {"ticker": ticker, "n_sika": len(s), "n_richbourse": 0, "n_communes": 0,
                    "debut": s["session_date"].min().date(), "fin": s["session_date"].max().date(), "n_fusion": len(s)}
        frames.append(out)
        infos.append(info)
    missing_in_sika = sorted(set(rich_files) - set(by_code))
    full = pd.concat(frames, ignore_index=True)
    full = full[["ticker", "session_date", "open", "high", "low", "close", "volume", "source", "close_sika", "facteur"]]
    full.to_csv(a.output, index=False, encoding="utf-8-sig")
    rep = pd.DataFrame(infos)
    rep.to_csv(a.report, index=False, encoding="utf-8-sig")

    print(f"{len(full):,} lignes, {full['ticker'].nunique()} codes -> {a.output}")
    print(f"Rapport par titre -> {a.report}")
    print(f"Séances ajoutées depuis Richbourse seul : {(full['source'] == 'richbourse').sum():,}")
    if "recale" in rep:
        rc = rep[rep["recale"].fillna(False).astype(bool)]
        print(f"Titres dont la clôture Sika a été recalée sur l'ajusté Richbourse (paliers durables d'au moins 15 séances) : {len(rc)}")
        for r in rc.itertuples():
            print(f"  {r.ticker:9s} sauts>35% : {int(r.sauts_sika_brut)} -> {int(r.sauts_fusion)} | paliers : {r.paliers_facteur or '-'}")
    if missing_in_sika:
        print("Exports Richbourse sans équivalent Sika (ignorés) :", missing_in_sika)


if __name__ == "__main__":
    main()
