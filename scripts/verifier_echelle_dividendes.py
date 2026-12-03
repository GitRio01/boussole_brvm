r"""Affiche les fractionnements/regroupements connus et quelques cours, pour savoir si les dividendes de Sika sont ajustés comme les cours.

    ..\.venv\Scripts\python.exe -m scripts.verifier_echelle_dividendes
"""
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Instrument, MarketPrice, CorporateAction

TITRES = ["SNTS.SN", "SLBC.CI", "BOAB.BJ", "BOAN.NE", "BOAC.CI", "BOABF.BF", "SDSC.CI", "SHEC.CI"]


def main() -> int:
    with SessionLocal() as db:
        ins = {i.ticker: i for i in db.scalars(select(Instrument))}
        print("Opérations sur titres en base :")
        for a in db.scalars(select(CorporateAction).order_by(CorporateAction.action_date)):
            i = db.get(Instrument, a.instrument_id)
            print(f"  {i.ticker:<9} {a.action_date} {a.kind} ratio={a.ratio} ({a.source}) {a.note or ''}")
        print("\nCours (dernier / début de chaque année) :")
        for t in TITRES:
            if t not in ins:
                continue
            ps = list(db.scalars(select(MarketPrice).where(MarketPrice.instrument_id == ins[t].id).order_by(MarketPrice.session_date)))
            if not ps:
                continue
            par_an = {}
            for p in ps:
                par_an.setdefault(p.session_date.year, p.close)
            print(f"  {t:<9} " + "  ".join(f"{a}:{c:g}" for a, c in sorted(par_an.items())) + f"  | dernier {ps[-1].session_date}: {ps[-1].close:g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
