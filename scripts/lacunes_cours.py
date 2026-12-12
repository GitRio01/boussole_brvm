r"""Quelles actions n'ont pas de cours certains jours de bourse ? (lecture seule : n'écrit rien en base)

    python -m scripts.lacunes_cours              # 15 derniers jours
    python -m scripts.lacunes_cours --jours 30

Un « jour de bourse » = un jour où au moins la moitié des actions ont un cours en base. Pour chaque action à qui il manque un de ces
jours, le script affiche sa dernière date en base, les jours manquants, son dernier volume et les relevés en direct d'aujourd'hui :
cela permet de distinguer un titre non collecté (aucun relevé, pas de cours) d'un titre peu échangé (cours chez Sika mais pas encore en base).
"""
import argparse
import sys
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import func, select

from app.database import SessionLocal, check_connection
from app.models import Instrument, IntradayQuote, MarketPrice


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--jours", type=int, default=15)
    a = p.parse_args()
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL dans .env (projet Supabase en pause ?).")
        return 2
    today = date.today()
    with SessionLocal() as db:
        actions = [t for (t,) in db.execute(select(Instrument.ticker).where(Instrument.instrument_type == "action").order_by(Instrument.ticker))]
        rows = db.execute(select(Instrument.ticker, MarketPrice.session_date, MarketPrice.volume, MarketPrice.source)
                          .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                          .where(Instrument.instrument_type == "action", MarketPrice.session_date >= today - timedelta(days=a.jours))).all()
        derniere = dict(db.execute(select(Instrument.ticker, func.max(MarketPrice.session_date)).join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                                   .where(Instrument.instrument_type == "action").group_by(Instrument.ticker)).all())
        direct = {t: (n, h) for t, n, h in db.execute(
            select(Instrument.ticker, func.count(), func.max(IntradayQuote.quoted_at)).join(IntradayQuote, IntradayQuote.instrument_id == Instrument.id)
            .where(IntradayQuote.quoted_at >= datetime.combine(today, datetime.min.time())).group_by(Instrument.ticker))}
    df = pd.DataFrame(rows, columns=["ticker", "jour", "volume", "source"])
    if df.empty or not actions:
        print("Aucun cours récent en base.")
        return 1
    par_jour = df.groupby("jour")["ticker"].nunique()
    seances = sorted(j for j, n in par_jour.items() if n >= 0.5 * len(actions))
    print(f"== Actions ayant un cours, par jour ({len(actions)} actions)")
    for j, n in par_jour.items():
        print(f"  {j:%a %d/%m}  {n:3d}/{len(actions)}" + ("" if j in seances else "   (jour non retenu : moins de la moitié des actions)"))
    manquants = []
    for t in actions:
        vus = set(df.loc[df["ticker"] == t, "jour"])
        manque = [j for j in seances if j not in vus]
        if manque:
            dernier_vol = df[df["ticker"] == t].sort_values("jour")["volume"].iloc[-1] if vus else None
            manquants.append((t, derniere.get(t), manque, dernier_vol))
    print(f"\n== {len(manquants)} action(s) incomplète(s) sur {len(actions)} (séances retenues : {', '.join(f'{j:%d/%m}' for j in seances)})")
    for t, dern, manque, vol in manquants:
        n, h = direct.get(t, (0, None))
        live = f"{n} relevés en direct aujourd'hui (dernier à {h:%H:%M})" if n else "aucun relevé en direct aujourd'hui"
        print(f"  {t:<9} dernier cours en base : {dern:%d/%m/%Y}   manque : {', '.join(f'{j:%d/%m}' for j in manque)}   dernier volume : {vol}   {live}")
    if manquants:
        print("\nPour rattraper : python -m scripts.collect_daily --steps prices   (collecte incrémentale, après 17 h pour la séance du jour).")
        print("Si un titre reste manquant après cela, Sika ne publie pas de cours pour lui ces jours-là (titre non échangé) : envoyez-moi cette liste.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
