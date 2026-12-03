"""Enregistre manuellement un fractionnement (si la source ne l'a pas fourni).

    python -m scripts.add_action --ticker SNTS.SN --date 2026-10-26 --ratio 10 --note "10 pour 1"
    python -m scripts.add_action --ticker SNTS.SN --list
"""
import argparse
from datetime import date

from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import CorporateAction, Instrument
from app.pipeline.loaders import upsert_corporate_actions


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ticker", required=True)
    p.add_argument("--date", help="AAAA-MM-JJ : première séance APRÈS le fractionnement")
    p.add_argument("--ratio", type=float, help="actions nouvelles pour 1 ancienne (10 = 10 pour 1)")
    p.add_argument("--note", default="saisie manuelle")
    p.add_argument("--list", action="store_true", help="liste les fractionnements connus")
    a = p.parse_args()
    with SessionLocal() as db:
        if a.list:
            rows = db.execute(select(CorporateAction.action_date, CorporateAction.ratio, CorporateAction.source)
                              .join(Instrument).where(Instrument.ticker == a.ticker.upper())
                              .order_by(CorporateAction.action_date)).all()
            for r in rows:
                print(r.action_date, f"x{r.ratio:g}", r.source)
            return
        if not (a.date and a.ratio):
            raise SystemExit("--date et --ratio sont requis (ou --list).")
        n = upsert_corporate_actions(db, a.ticker, [{"action_date": date.fromisoformat(a.date), "ratio": a.ratio,
                                                     "note": a.note}], "manuel")
        print(f"{n} fractionnement enregistré pour {a.ticker.upper()}.")


if __name__ == "__main__":
    main()
