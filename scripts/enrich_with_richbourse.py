"""Enrichit l'historique Sika Finance avec les cours de clôture Richbourse (collectés à la main, dossier brvm_1980_2026).

    python scripts/enrich_with_richbourse.py            # écrit data/raw/brvm_historique_enrichi.csv + rapport
    python scripts/enrich_with_richbourse.py --dry-run  # affiche seulement le rapport

Principe (les fichiers d'origine ne sont jamais modifiés) :
  1. Sika est la référence : ses lignes (Open/High/Low/Close/Volume) sont gardées telles quelles.
  2. Richbourse n'apporte que les dates ABSENTES de Sika (avant le début de Sika, ou jours manquants).
  3. Richbourse n'a qu'un cours de clôture : on utilise « Cours Ajusté » (ajusté des divisions d'actions,
     comme Sika) et on pose Open = High = Low = Close. Ces lignes sont marquées ohlc_estime = 1.
  4. Sika et Richbourse n'ajustent pas toujours exactement de la même façon (facteur constant, ex. ×2 ou ×1,136).
     Le facteur Sika/Richbourse est mesuré sur les dates communes (médiane glissante) et appliqué aux lignes
     ajoutées, pour que la série reste continue au raccord, sans saut artificiel.
"""
import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]            # .../brvm_prediction
SIKA = ROOT / "data" / "raw" / "brvm_historique_sika.csv"
RICH_DIR = ROOT / "brvm_1980_2026"
OUT = ROOT / "data" / "raw" / "brvm_historique_enrichi.csv"
REPORT = ROOT / "resultats" / "enrichissement_richbourse_rapport.csv"


def load_rich(path: Path) -> pd.DataFrame:
    r = pd.read_csv(path, encoding="utf-8-sig")
    r["d"] = pd.to_datetime(r["Date"], errors="coerce")
    r["close"] = pd.to_numeric(r["Cours Ajuste"], errors="coerce")
    r["vol"] = pd.to_numeric(r["Volume Ajuste Total"], errors="coerce")
    r = r.dropna(subset=["d", "close"])
    r = r[r["close"] > 0].drop_duplicates("d").set_index("d").sort_index()
    return r[["close", "vol"]]


def factors(rich: pd.DataFrame, sika: pd.DataFrame) -> tuple[pd.Series, float]:
    """Facteur Sika/Richbourse de chaque date Richbourse (médiane glissante des dates communes, valeur la plus proche)."""
    both = rich.join(sika[["Close", "Volume"]], how="inner")
    if both.empty:
        return pd.Series(1.0, index=rich.index), 1.0
    ratio = (both["Close"] / both["close"]).rolling(21, center=True, min_periods=1).median()
    known = ratio.index
    idx = np.searchsorted(known.values, rich.index.values)
    idx = np.clip(idx, 1, len(known) - 1) if len(known) > 1 else np.zeros(len(rich), dtype=int)
    if len(known) > 1:
        left, right = known[idx - 1], known[idx]
        pick = np.where((rich.index - left) <= (right - rich.index), left, right)
        fac = pd.Series(ratio.loc[pick].values, index=rich.index)
    else:
        fac = pd.Series(ratio.iloc[0], index=rich.index)
    vr = (both["Volume"] / both["vol"].replace(0, np.nan)).replace([np.inf, -np.inf], np.nan).dropna()
    return fac, float(vr.head(60).median()) if len(vr) else 1.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    s = pd.read_csv(SIKA, encoding="utf-8-sig")
    s["d"] = pd.to_datetime(s["date_parsed"])
    s["code"] = s["ticker"].str.split(".").str[0]
    s["source"], s["ohlc_estime"] = "sika", 0
    suffix = s.drop_duplicates("code").set_index("code")["ticker"].to_dict()

    added, rep = [], []
    for f in sorted(RICH_DIR.glob("*.csv")):
        m = re.search(r"\(([A-Z]+)\)", f.name)
        if not m:
            continue
        code = m.group(1)
        rich = load_rich(f)
        sk = s[s["code"] == code].set_index("d").sort_index()
        new_dates = rich.index.difference(sk.index)
        fac, vfac = factors(rich, sk)
        new = rich.loc[new_dates].copy()
        price = (new["close"] * fac.loc[new_dates]).round(2)
        rows = pd.DataFrame({
            "Date": new.index.strftime("%d/%m/%Y"), "Open": price.values, "High": price.values, "Low": price.values,
            "Close": price.values, "Volume": (new["vol"].fillna(0) * vfac).round().astype("int64").values,
            "ticker": suffix.get(code, f"{code}.ci"), "date_parsed": new.index.strftime("%Y-%m-%d"),
            "d": new.index, "code": code, "source": "richbourse", "ohlc_estime": 1,
        })
        added.append(rows)
        both = rich.join(sk[["Close"]], how="inner")
        resid = (both["Close"] / (both["close"] * fac.reindex(both.index)) - 1).abs() if len(both) else pd.Series(dtype=float)
        rep.append({
            "code": code, "sika_debut": sk.index.min().date() if len(sk) else None, "rich_debut": rich.index.min().date(),
            "lignes_sika": len(sk), "lignes_ajoutees": len(rows),
            "avant_sika": int((new.index < sk.index.min()).sum()) if len(sk) else len(rows),
            "jours_manquants_combles": int((new.index >= sk.index.min()).sum()) if len(sk) else 0,
            "facteur_min": round(float(fac.min()), 4), "facteur_max": round(float(fac.max()), 4),
            "facteur_volume": round(vfac, 4), "dates_communes": len(both),
            "ecart_median_commun_pct": round(float(resid.median() * 100), 3) if len(resid) else None,
            "debut_final": min(rich.index.min(), sk.index.min() if len(sk) else rich.index.min()).date(),
        })

    out = pd.concat([s] + added, ignore_index=True).sort_values(["code", "d"]).reset_index(drop=True)
    # contrôle : sauts journaliers > 35 % sur les lignes ajoutées (probable raccord ou erreur de saisie)
    out["ret"] = out.groupby("code")["Close"].pct_change()
    jumps = out[(out["ohlc_estime"] == 1) & (out["ret"].abs() > 0.35)][["code", "date_parsed", "Close", "ret"]]
    rapport = pd.DataFrame(rep)
    print(rapport.to_string(index=False))
    print(f"\nLignes Sika : {len(s)} | ajoutées : {len(out) - len(s)} | total : {len(out)}")
    print(f"Sauts > 35 % sur lignes ajoutées : {len(jumps)}")
    if len(jumps):
        print(jumps.head(30).to_string(index=False))
    if a.dry_run:
        return
    REPORT.parent.mkdir(exist_ok=True)
    rapport.to_csv(REPORT, index=False, encoding="utf-8-sig")
    jumps.to_csv(REPORT.with_name("enrichissement_richbourse_sauts.csv"), index=False, encoding="utf-8-sig")
    cols = ["Date", "Open", "High", "Low", "Close", "Volume", "ticker", "date_parsed", "source", "ohlc_estime"]
    out[cols].to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"\nÉcrit : {OUT}\nRapport : {REPORT}")


if __name__ == "__main__":
    main()
