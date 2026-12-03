r"""Corrections de données issues de l'audit. Chaque commande est en SIMULATION par défaut : elle écrit un CSV dans data/audit/
que tu relis ; --apply n'écrit en base qu'à partir de ce CSV (supprime les lignes que tu ne veux pas appliquer).

    python -m scripts.corriger_donnees coquilles                       # liste les cours d'une seule séance faux (× ou ÷ 5-10, retour le lendemain)
    python -m scripts.corriger_donnees coquilles --apply --csv data/audit/coquilles_AAAAMMJJ.csv
    python -m scripts.corriger_donnees splits                          # sauts de cours persistants au rapport entier (2, 5, 10...) non enregistrés
    python -m scripts.corriger_donnees splits --apply --csv data/audit/splits_AAAAMMJJ.csv
    python -m scripts.corriger_donnees coquilles --seuil 0.2           # idem avec un seuil de 20 % (séances fantômes les jours fériés, etc.)
    python -m scripts.corriger_donnees dividendes                      # dividendes Sika sans ticker : propose le rattachement
    python -m scripts.corriger_donnees dividendes --apply
    python -m scripts.corriger_donnees obligations                     # cotations d'obligations à cours <= 0 : liste, puis --apply met le cours à « vide »

Coquilles : --apply SUPPRIME la séance fausse après l'avoir sauvegardée (data/audit/coquilles_supprimees_*.csv) : un cours absent
vaut mieux qu'un cours faux. Fractionnements : --apply enregistre (ticker, date, rapport) comme `add_action`, puis les cours
sont ajustés à la lecture. Un regroupement (rapport < 1) est listé mais jamais appliqué automatiquement.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, select, update

from app.config import setup_logging
from app.database import SessionLocal, check_connection
from app.models import Bond, BondQuote, CorporateAction, Dividend, Instrument, MarketPrice
from app.nlp import companies
from app.pipeline.loaders import upsert_corporate_actions

OUT = Path("data/audit")
STAMP = datetime.now().strftime("%Y%m%d")
RATIOS = [2, 3, 4, 5, 8, 10, 20, 50, 100]
SEUIL_PIC = 0.20     # écart minimal en une séance pour parler de pic (partagé avec scripts.audit_donnees)
RETOUR_PIC = 0.10    # après le pic, le cours doit être revenu à moins de 10 % du niveau d'avant (au-delà : volatilité réelle)


def charger_cours(db) -> pd.DataFrame:
    rows = db.execute(select(MarketPrice.id, Instrument.ticker, MarketPrice.session_date, MarketPrice.close, MarketPrice.volume,
                             MarketPrice.source).join(Instrument, Instrument.id == MarketPrice.instrument_id)
                      .where(Instrument.instrument_type == "action").order_by(Instrument.ticker, MarketPrice.session_date)).all()
    df = pd.DataFrame(rows, columns=["id", "ticker", "date", "close", "volume", "source"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    return df[df["close"] > 0].reset_index(drop=True)


def detecter_coquilles(df: pd.DataFrame, seuil: float = SEUIL_PIC, max_jours: int = 3) -> pd.DataFrame:
    """Séances isolées (1 à `max_jours` de suite) dont le cours s'écarte de plus de `seuil` du cours d'avant, puis revient
    à moins de RETOUR_PIC de ce cours : la dernière séance « normale » avant et la première après se ressemblent."""
    out = []
    for t, g in df.groupby("ticker", sort=False):
        c = g["close"].to_numpy(dtype=float)
        n = len(c)
        pris = set()
        for i in range(1, n - 1):
            if i in pris or abs(c[i] / c[i - 1] - 1) <= seuil:
                continue
            for L in range(1, max_jours + 1):
                if i + L >= n:
                    break
                run = c[i:i + L]
                if np.all(np.abs(run / c[i - 1] - 1) > seuil) and abs(c[i + L] / c[i - 1] - 1) < RETOUR_PIC:
                    for k in range(i, i + L):
                        pris.add(k)
                        r = g.iloc[k]
                        out.append(dict(id=r["id"], ticker=t, date=r["date"], close=r["close"], prev=c[i - 1], next=c[i + L],
                                        facteur=round(r["close"] / ((c[i - 1] + c[i + L]) / 2), 2), volume=r["volume"], source=r["source"]))
                    break
    return pd.DataFrame(out, columns=["id", "ticker", "date", "close", "prev", "next", "facteur", "volume", "source"])


def detecter_splits(db, df: pd.DataFrame) -> pd.DataFrame:
    connus = {(t, d) for t, d in db.execute(select(Instrument.ticker, CorporateAction.action_date)
                                            .join(CorporateAction, CorporateAction.instrument_id == Instrument.id)).all()}
    res = []
    for t, g in df.groupby("ticker"):
        g = g.reset_index(drop=True)
        c = g["close"].to_numpy()
        for i in range(5, len(g) - 5):
            r = c[i] / c[i - 1]
            if 0.85 < r < 1.5 and not (r < 0.5):
                continue
            avant, apres = np.median(c[i - 5:i]), np.median(c[i:i + 5])
            niveau = apres / avant                          # niveau persistant (une coquille d'un jour ne passe pas ce test)
            if niveau < 1:
                k = 1 / niveau
                sens = "fractionnement"
            else:
                k = niveau
                sens = "regroupement"
            proche = min(RATIOS, key=lambda x: abs(x - k) / x)
            if abs(proche - k) / proche > 0.12:
                continue
            d0 = g.loc[i, "date"]
            if any((t, d0 + pd.Timedelta(days=j).to_pytimedelta()) in connus for j in range(-4, 5)):
                continue
            res.append(dict(ticker=t, date=d0, sens=sens, rapport=proche if sens == "fractionnement" else round(1 / proche, 4),
                            cours_avant=round(float(avant), 1), cours_apres=round(float(apres), 1),
                            volume_avant=int(g.loc[i - 5:i - 1, "volume"].median()), volume_apres=int(g.loc[i:i + 4, "volume"].median())))
    return pd.DataFrame(res)


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("quoi", choices=["coquilles", "splits", "dividendes", "obligations"])
    ap.add_argument("--seuil", type=float, default=SEUIL_PIC, help="coquilles : écart minimal en une séance (0.2 = 20 %%)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--csv")
    a = ap.parse_args()
    if not check_connection():
        raise SystemExit("Base inaccessible : vérifie DATABASE_URL dans .env.")
    OUT.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        if a.quoi == "dividendes":
            return dividendes(db, a.apply)
        if a.quoi == "obligations":
            return obligations(db, a.apply)
        if a.apply:
            if not a.csv:
                raise SystemExit("--apply demande --csv (le fichier relu).")
            sel = pd.read_csv(a.csv, parse_dates=["date"])
            if a.quoi == "coquilles":
                ids = [int(x) for x in sel["id"]]
                sel.to_csv(OUT / f"coquilles_supprimees_{STAMP}.csv", index=False)
                for k in range(0, len(ids), 200):
                    db.execute(delete(MarketPrice).where(MarketPrice.id.in_(ids[k:k + 200])))
                db.commit()
                print(f"{len(ids)} séances fausses supprimées (copie : coquilles_supprimees_{STAMP}.csv).")
            else:
                n = 0
                for r in sel.itertuples():
                    if str(r.sens) != "fractionnement" or r.rapport < 2:
                        print(f"ignoré (regroupement, à traiter à la main) : {r.ticker} {r.date.date()}")
                        continue
                    n += upsert_corporate_actions(db, r.ticker, [{"action_date": r.date.date(), "ratio": float(r.rapport),
                                                                  "note": "détecté par l'audit, vérifié à la main"}], "audit")
                print(f"{n} fractionnement(s) enregistré(s).")
            return
        df = charger_cours(db)
        if a.quoi == "coquilles":
            res = detecter_coquilles(df, a.seuil)
            f = OUT / f"coquilles_{STAMP}.csv"
            print(f"{len(res)} cours isolés faux sur {res['ticker'].nunique() if len(res) else 0} titres.")
            if len(res):
                print(res.groupby("ticker").size().sort_values(ascending=False).head(15).to_string())
        else:
            res = detecter_splits(db, df)
            f = OUT / f"splits_{STAMP}.csv"
            print(f"{len(res)} sauts persistants candidats.")
            if len(res):
                print(res.to_string(index=False))
                print("Vérifie chaque ligne (avis de la BRVM) puis garde dans le CSV seulement les vrais fractionnements.")
        res.to_csv(f, index=False)
        print(f"Détail : {f}  (relis, supprime les lignes à ne pas traiter, puis relance avec --apply --csv {f})")


def obligations(db, apply: bool) -> None:
    rows = db.execute(select(BondQuote.id, Bond.code, BondQuote.quote_date, BondQuote.price_value)
                      .join(Bond, Bond.id == BondQuote.bond_id).where(BondQuote.price_value <= 0)
                      .order_by(Bond.code, BondQuote.quote_date)).all()
    df = pd.DataFrame(rows, columns=["id", "code", "date", "cours"])
    print(f"{len(df)} cotations d'obligations à cours <= 0 (probablement « pas de cotation » lu comme 0).")
    if len(df):
        print(df.to_string(index=False))
    f = OUT / f"obligations_cours_nuls_{STAMP}.csv"
    df.to_csv(f, index=False)
    if apply and len(df):
        db.execute(update(BondQuote).where(BondQuote.id.in_([int(x) for x in df["id"]])).values(price_value=None))
        db.commit()
        print(f"{len(df)} cours mis à vide (lignes conservées ; sauvegarde : {f}).")
    elif not apply:
        print("Simulation : relance avec --apply pour mettre ces cours à vide.")


def dividendes(db, apply: bool) -> None:
    code_to = {c: t for c, t in db.execute(select(Instrument.code, Instrument.ticker)).all()}
    rows = db.scalars(select(Dividend).where(Dividend.ticker.is_(None))).all()
    ok, non = [], {}
    for d in rows:
        t = code_to.get(companies.company_to_code(d.company) or "")
        if t:
            ok.append((d, t))
        else:
            non.setdefault(d.company, []).append(d.year)
    print(f"{len(rows)} dividendes sans ticker : {len(ok)} rattachables, {sum(len(v) for v in non.values())} non reconnus.")
    for c, ys in sorted(non.items()):
        print(f"  non reconnu : {c!r} ({min(ys)}-{max(ys)}, {len(ys)} lignes)")
    if apply:
        for d, t in ok:
            d.ticker = t
        db.commit()
        print(f"{len(ok)} dividendes rattachés.")
    else:
        print("Simulation : relance avec --apply pour écrire.")


if __name__ == "__main__":
    main()
