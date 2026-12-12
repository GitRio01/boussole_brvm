r"""Jours de bourse absents ou incomplets dans la base depuis une date (lecture seule : n'écrit rien).

    python -m scripts.jours_absents                      # depuis le 2026-10-01
    python -m scripts.jours_absents --depuis 2026-10-01

Pour chaque jour ouvré : nombre d'actions ayant un cours, et nombre de lignes encore « provisoires » (source sika_live, jamais remplacées par
la collecte officielle). Un jour sans aucune ligne peut être un jour férié ou une collecte manquée : à confirmer.
"""
import argparse
import sys
from datetime import date, timedelta

from sqlalchemy import case, func, select

from app.database import SessionLocal, check_connection
from app.models import Instrument, MarketPrice


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--depuis", default="2026-10-01", help="première date contrôlée (AAAA-MM-JJ)")
    a = p.parse_args()
    depuis = date.fromisoformat(a.depuis)
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL dans .env (projet Supabase en pause ?).")
        return 2
    with SessionLocal() as db:
        n_actions = db.scalar(select(func.count()).select_from(Instrument).where(Instrument.instrument_type == "action")) or 0
        lignes = db.execute(
            select(MarketPrice.session_date, func.count(),
                   func.sum(case((MarketPrice.source == "sika_live", 1), else_=0)))
            .join(Instrument, Instrument.id == MarketPrice.instrument_id)
            .where(Instrument.instrument_type == "action", MarketPrice.session_date >= depuis)
            .group_by(MarketPrice.session_date)).all()
        dernier = db.scalar(select(func.max(MarketPrice.session_date)).join(Instrument, Instrument.id == MarketPrice.instrument_id)
                            .where(Instrument.instrument_type == "action"))
    par_jour = {j: (int(n), int(live or 0)) for j, n, live in lignes}
    normal = max((n for n, _ in par_jour.values()), default=0)       # nombre d'actions d'un jour complet
    print(f"Dernier cours d'action en base : {dernier}")
    print(f"Actions en base : {n_actions} ; jour complet de référence : {normal} actions\n")
    print(f"{'jour':<12}{'actions':>8}{'provisoires':>13}  état")
    absents, incomplets, provisoires = [], [], []
    j, fin = depuis, date.today()
    while j <= fin:
        if j.weekday() < 5:
            n, live = par_jour.get(j, (0, 0))
            if n == 0:
                etat = "ABSENT" + ("  (séance du jour : collecte après 17 h)" if j == fin else "  (férié ou collecte manquée)")
                if j != fin:
                    absents.append(j)
            elif n < 0.8 * normal:
                etat = f"INCOMPLET ({normal - n} actions manquantes)"
                incomplets.append(j)
            else:
                etat = "ok"
            if live:
                etat += f"  [{live} ligne(s) provisoire(s)]"
                provisoires.append(j)
            print(f"{j:%a %d/%m/%Y}{n:>8}{live:>13}  {etat}")
        j += timedelta(days=1)
    print(f"\nJours absents      : {len(absents)}  {', '.join(f'{d:%d/%m}' for d in absents)}")
    print(f"Jours incomplets   : {len(incomplets)}  {', '.join(f'{d:%d/%m}' for d in incomplets)}")
    print(f"Jours provisoires  : {len(provisoires)}  (lignes sika_live à remplacer par les cours officiels)")
    return 0


if __name__ == "__main__":
    sys.exit(main())