"""Remplace les cours provisoires (source 'sika_live') par les cours officiels Sika.

La collecte quotidienne ne traite que les séances postérieures à la dernière séance confirmée : une ligne provisoire
plus ancienne n'est jamais remplacée. Ce script les corrige.

    python -m scripts.rattrapage_provisoires                 # simulation (n'écrit rien)
    python -m scripts.rattrapage_provisoires --apply         # écrit en base
    python -m scripts.rattrapage_provisoires --depuis 2026-10-01 --tickers BNBC.CI SAFC.CI

Pour chaque titre : téléchargement Sika depuis 15 jours avant la 1re ligne provisoire, recalage sur la base (facteur =
cours en base / cours Sika à la séance officielle commune la plus proche), puis réécriture des séances provisoires.
Un titre est ignoré (et signalé) si le facteur change entre deux séances officielles (dividende au milieu) ou dépasse 15 %.
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select

from app.config import setup_logging
from app.collectors.prices import REBASE_MAX, sika_ticker_for
from app.database import SessionLocal, check_connection
from app.models import Instrument, MarketPrice
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from scripts.download_sika_history import get_full_history, make_session

TOL = 0.02


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apply", action="store_true", help="écrire en base (sinon simulation)")
    p.add_argument("--depuis", default="2026-10-01")
    p.add_argument("--tickers", nargs="*")
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    depuis = date.fromisoformat(a.depuis)
    web = make_session()
    ok = ignores = 0
    with SessionLocal() as db:
        lignes = db.execute(select(Instrument.id, Instrument.ticker, MarketPrice.session_date)
                            .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                            .where(MarketPrice.source == "sika_live", MarketPrice.session_date >= depuis)
                            .order_by(Instrument.ticker, MarketPrice.session_date)).all()
        db.commit()
        par_titre: dict[tuple[int, str], list[date]] = {}
        for iid, t, d in lignes:
            if not a.tickers or t in {x.upper() for x in a.tickers}:
                par_titre.setdefault((iid, t), []).append(d)
        print(f"{len(lignes)} ligne(s) provisoire(s) sur {len(par_titre)} titre(s) depuis {depuis}\n")
        for (iid, t), prov in par_titre.items():
            sika_t = sika_ticker_for(t)
            if not sika_t:
                print(f"{t:10s} ignoré : code inconnu de Sika"); ignores += 1; continue
            debut, fin = min(prov), max(prov)
            hist = db.execute(select(MarketPrice.session_date, MarketPrice.close, MarketPrice.source)
                              .where(MarketPrice.instrument_id == iid, MarketPrice.session_date >= debut - timedelta(days=15))
                              .order_by(MarketPrice.session_date)).all()
            db.commit()
            base = {d: c for d, c, s in hist if s != "sika_live"}
            avant = [d for d in sorted(base) if d < debut]
            apres = [d for d in sorted(base) if d > fin]
            df = get_full_history(web, sika_t, (debut - timedelta(days=15)).isoformat(), date.today().isoformat())
            if df is None or df.empty:
                print(f"{t:10s} ignoré : Sika ne renvoie rien"); ignores += 1; continue
            df = df.assign(session_date=pd.to_datetime(df["date_parsed"]))
            sk = {r.session_date.date(): r.Close for r in df.itertuples()}
            facteurs = {}
            for nom, ds in (("avant", avant[::-1]), ("après", apres)):
                for d in ds:
                    if d in sk and sk[d]:
                        facteurs[nom] = (d, base[d] / sk[d]); break
            if not facteurs:
                print(f"{t:10s} ignoré : aucune séance officielle commune pour recaler"); ignores += 1; continue
            fs = [f for _, f in facteurs.values()]
            if len(fs) == 2 and abs(fs[0] / fs[1] - 1) > TOL:
                print(f"{t:10s} ignoré : facteur différent avant/après ({fs[0]:.4f} / {fs[1]:.4f}), dividende entre les deux ? à traiter à la main")
                ignores += 1; continue
            f = fs[-1] if "après" in facteurs else fs[0]
            if abs(f - 1) > REBASE_MAX:
                print(f"{t:10s} ignoré : écart {abs(f-1):.0%} > {REBASE_MAX:.0%} (opération sur titres ?)"); ignores += 1; continue
            manquants = [d for d in prov if d not in sk]
            borne = apres[0] if apres else fin
            lot = df[(df["session_date"].dt.date >= (avant[-1] if avant else debut)) & (df["session_date"].dt.date <= borne)]
            lot = lot.assign(**{c: lot[c] * f for c in ("Open", "High", "Low", "Close")})
            clean, _ = clean_prices(lot.assign(ticker=t)[["ticker", "session_date", "Open", "High", "Low", "Close", "Volume"]])
            etat = f"{len(prov)} ligne(s), facteur {f:.4f}" + (f", ABSENTES chez Sika : {manquants}" if manquants else "")
            if a.apply and len(clean):
                n = upsert_prices(db, clean, "sika_api", reference_rows=1 if avant else 0)
                print(f"{t:10s} corrigé  : {etat} ({n} séance(s) écrites)")
            else:
                print(f"{t:10s} à corriger : {etat}")
            ok += 1
    print(f"\n{ok} titre(s) {'corrigés' if a.apply else 'corrigeables'}, {ignores} ignoré(s)." + ("" if a.apply else "  Relancer avec --apply pour écrire."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
