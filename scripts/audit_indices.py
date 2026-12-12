r"""Audit des indices (et des actions inactives) : dernière séance, jours absents par rapport au calendrier de bourse. Lecture seule.

    python -m scripts.audit_indices --depuis 2026-10-01

Calendrier de référence = jours où au moins 20 actions ont un cours. Un indice est « inactif » si sa dernière séance est
antérieure au début de la période (anciens indices sectoriels arrêtés fin 2025, titres radiés...).
"""
import argparse
from datetime import date

from sqlalchemy import func, select

from app.database import SessionLocal, check_connection
from app.models import Instrument, MarketPrice


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--depuis", default="2026-10-01")
    a = p.parse_args()
    depuis = date.fromisoformat(a.depuis)
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL.")
        return 2
    with SessionLocal() as db:
        cal = sorted(d for d, n in db.execute(
            select(MarketPrice.session_date, func.count()).join(Instrument, Instrument.id == MarketPrice.instrument_id)
            .where(Instrument.instrument_type == "action", MarketPrice.session_date >= depuis)
            .group_by(MarketPrice.session_date)).all() if n >= 20)
        print(f"Calendrier de bourse depuis {depuis} : {len(cal)} séances (du {cal[0]} au {cal[-1]})\n")
        for typ, titre in (("action", "ACTIONS sans cours récent"), ("indice", "INDICES")):
            rows = db.execute(
                select(Instrument.ticker, func.max(MarketPrice.session_date), func.count())
                .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                .where(Instrument.instrument_type == typ).group_by(Instrument.ticker).order_by(Instrument.ticker)).all()
            sans = [t for t in db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == typ)) if t not in {r[0] for r in rows}]
            print(f"== {titre}" if typ == "action" else f"== {titre} ({len(rows)} en base)")
            for t, dernier, total in rows:
                if typ == "action" and dernier >= cal[-1]:
                    continue
                if dernier < cal[0]:
                    print(f"  {t:12s} INACTIF : dernière séance {dernier}  ({total} lignes au total)")
                    continue
                dates = {d for d, in db.execute(select(MarketPrice.session_date).join(Instrument, Instrument.id == MarketPrice.instrument_id)
                                                .where(Instrument.ticker == t, MarketPrice.session_date >= depuis))}
                abs_ = [d for d in cal if d not in dates]
                tail = f"{len(abs_)} séance(s) absente(s)" + (" : " + ", ".join(f"{d:%d/%m}" for d in abs_[:12]) + (" ..." if len(abs_) > 12 else "") if abs_ else "")
                print(f"  {t:12s} dernière {dernier}  | {len(dates)}/{len(cal)} séances  | {tail}")
            for t in sans:
                print(f"  {t:12s} AUCUN cours en base")
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
