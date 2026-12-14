r"""La collecte automatique (GitHub Actions) tourne-t-elle ? Lecture seule.

    python -m scripts.historique_collecte            # 21 derniers jours
    python -m scripts.historique_collecte --jours 45

Collecte du soir : lancée par GitHub à 17:05 UTC (heure d'Abidjan), elle écrit une ligne par étape dans `journal_collecte`.
Une exécution entre 17:00 et 18:30 = GitHub ; une exécution à une autre heure = lancement manuel depuis ton PC.
Collecte en direct : elle n'écrit pas dans le journal ; on compte les relevés par jour dans `cours_intraday` (heure du dernier relevé).
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from app.database import SessionLocal, check_connection
from app.models import CollectionRun, IntradayQuote


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--jours", type=int, default=21)
    a = p.parse_args()
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL.")
        return 2
    depuis = datetime.utcnow() - timedelta(days=a.jours)
    with SessionLocal() as db:
        runs = db.execute(select(CollectionRun.started_at, CollectionRun.step, CollectionRun.status, CollectionRun.message)
                          .where(CollectionRun.started_at >= depuis).order_by(CollectionRun.started_at)).all()
        live = db.execute(select(func.date(IntradayQuote.quoted_at, type_=__import__("sqlalchemy").Date), func.count(),
                                 func.min(IntradayQuote.quoted_at), func.max(IntradayQuote.quoted_at))
                          .where(IntradayQuote.quoted_at >= depuis).group_by(func.date(IntradayQuote.quoted_at, type_=__import__("sqlalchemy").Date))).all()
    par_jour = defaultdict(list)
    for t, step, status, msg in runs:
        par_jour[t.date()].append((t, step, status, msg))
    live_j = {d: (n, mn, mx) for d, n, mn, mx in live}
    print(f"{'jour':<14}{'collecte du soir (journal)':<48}{'relevés en direct'}")
    j, fin = depuis.date(), date.today()
    while j <= fin:
        if j.weekday() < 5:
            lignes = par_jour.get(j, [])
            soir = [x for x in lignes if x[1] == "prices"]
            if soir:
                t = soir[-1][0]
                origine = "GitHub" if 17 <= t.hour < 19 else "manuelle"
                etat = f"{t:%H:%M} UTC  {origine:<9} prices={soir[-1][2]}"
                if any(x[2] == "erreur" for x in lignes):
                    etat += "  ERREUR : " + ", ".join(sorted({x[1] for x in lignes if x[2] == 'erreur'}))
            else:
                etat = "AUCUNE exécution"
            n = live_j.get(j)
            d = f"{n[0]} relevés ({n[1]:%H:%M}-{n[2]:%H:%M})" if n else "aucun"
            print(f"{j:%a %d/%m/%Y}  {etat:<48}{d}")
        j += timedelta(days=1)
    print("\nErreurs récentes :")
    err = [x for x in runs if x[2] == "erreur"][-5:]
    for t, step, status, msg in err:
        print(f"  {t:%d/%m %H:%M} {step}: {(msg or '')[:160]}")
    if not err:
        print("  aucune")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
