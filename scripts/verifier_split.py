r"""Contrôle un fractionnement enregistré : cours bruts autour de la date, et annulation si le cours est continu.

    python -m scripts.verifier_split --ticker SNTS.SN --date 2026-10-26
    python -m scripts.verifier_split --ticker SNTS.SN --date 2026-10-26 --annuler   # supprime SEULEMENT la ligne de fractionnement
"""
import argparse
from datetime import date, timedelta

from sqlalchemy import delete, select

from app.database import SessionLocal
from app.models import CorporateAction, Instrument, MarketPrice


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--annuler", action="store_true")
    a = ap.parse_args()
    d0 = date.fromisoformat(a.date)
    with SessionLocal() as db:
        iid = db.scalar(select(Instrument.id).where(Instrument.ticker == a.ticker.upper()))
        if iid is None:
            raise SystemExit("Ticker inconnu.")
        rows = db.execute(select(MarketPrice.session_date, MarketPrice.close, MarketPrice.volume, MarketPrice.source)
                          .where(MarketPrice.instrument_id == iid, MarketPrice.session_date >= d0 - timedelta(days=15),
                                 MarketPrice.session_date <= d0 + timedelta(days=15)).order_by(MarketPrice.session_date)).all()
        print("Cours bruts (non ajustés) :")
        for r in rows:
            print(f"  {r.session_date}  cours {r.close:>10.1f}  volume {r.volume:>9}  {r.source}")
        if a.annuler:
            n = db.execute(delete(CorporateAction).where(CorporateAction.instrument_id == iid, CorporateAction.action_date == d0)).rowcount
            db.commit()
            print(f"{n} ligne(s) de fractionnement supprimée(s) ; les cours n'ont pas été touchés.")


if __name__ == "__main__":
    main()
