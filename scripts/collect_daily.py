"""Collecte quotidienne : cours (API Sika), actualités (Sika + RSS), communiqués et documents PDF, dividendes.

    python -m scripts.collect_daily                       # tout
    python -m scripts.collect_daily --steps prices        # seulement les cours
    python -m scripts.collect_daily --steps news rss      # seulement les actualités
    python -m scripts.collect_daily --dry-run             # lit sans écrire en base
    python -m scripts.collect_daily --steps docs --doc-pages 5 --doc-max-new 500   # rattrapage de documents

Chaque étape est indépendante et journalisée dans la table journal_collecte (état : ok / partiel / erreur).
Code de sortie 1 si une étape est en erreur (utile pour le Planificateur de tâches Windows).
"""
import argparse
import sys

from app.collectors.pipeline import RUNNERS, STEPS, run_steps
from app.config import setup_logging
from app.database import SessionLocal, check_connection


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--steps", nargs="+", choices=sorted(RUNNERS), default=STEPS)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--doc-pages", type=int, default=1, help="pages de liste parcourues par source de documents")
    p.add_argument("--doc-max-new", type=int, default=50, help="nouveaux PDF maximum par source et par exécution")
    p.add_argument("--rss-pages", type=int, default=1, help="pages d'archive des flux RSS (rattrapage de l'historique)")
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    with SessionLocal() as db:
        results = run_steps(db, a.steps, dry_run=a.dry_run, doc_pages=a.doc_pages, doc_max_new=a.doc_max_new, rss_pages=a.rss_pages)
    for r in results:
        print(f"{r['step']:12s} {r['status']:8s} +{r['n']:<6d} {r['message']}")
    return 1 if any(r["status"] == "erreur" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
