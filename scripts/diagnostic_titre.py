r"""Montre les dernières séances brutes d'un titre et ses opérations sur titres : sert à comprendre une variation anormale.

    python -m scripts.diagnostic_titre SHEC.CI
"""
import sys

from sqlalchemy import select

from app.database import SessionLocal
from app.models import CorporateAction, Instrument, MarketPrice


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage : python -m scripts.diagnostic_titre TICKER")
        return 2
    t = sys.argv[1].upper()
    with SessionLocal() as db:
        inst = db.scalar(select(Instrument).where(Instrument.ticker == t))
        if inst is None:
            print("Titre inconnu :", t)
            return 1
        print(f"== {t} : dernières séances en base (valeurs brutes, non ajustées)")
        for r in db.scalars(select(MarketPrice).where(MarketPrice.instrument_id == inst.id).order_by(MarketPrice.session_date.desc()).limit(8)):
            print(f"{r.session_date}  ouv {r.open}  haut {r.high}  bas {r.low}  clôt {r.close}  vol {r.volume}  var {r.variation}  source {r.source}")
        print("== opérations sur titres")
        for a in db.scalars(select(CorporateAction).where(CorporateAction.instrument_id == inst.id).order_by(CorporateAction.action_date)):
            print(f"{a.action_date}  {a.kind}  ratio {a.ratio}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
