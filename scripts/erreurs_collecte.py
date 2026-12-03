r"""Liste les exécutions de collecte en erreur ou partielles des 14 derniers jours, avec leur message (lecture seule).

    python -m scripts.erreurs_collecte
    python -m scripts.erreurs_collecte --jours 30
"""
import argparse
from datetime import datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models import CollectionRun


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jours", type=int, default=14)
    a = ap.parse_args()
    depuis = datetime.utcnow() - timedelta(days=a.jours)
    with SessionLocal() as db:
        rows = db.execute(select(CollectionRun.step, CollectionRun.started_at, CollectionRun.status, CollectionRun.n_items, CollectionRun.message)
                          .where(CollectionRun.started_at >= depuis, CollectionRun.status.in_(["erreur", "partiel"]))
                          .order_by(CollectionRun.step, CollectionRun.started_at)).all()
    print(f"{len(rows)} exécution(s) en erreur ou partielles depuis {a.jours} jours.")
    for r in rows:
        print(f"\n[{r.step}] {r.started_at:%d/%m/%Y %H:%M} — {r.status} — {r.n_items} élément(s)")
        print("   " + (r.message or "(pas de message)")[:600].replace("\n", " "))


if __name__ == "__main__":
    main()
