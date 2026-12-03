"""Importe les données déjà collectées (CSV) dans la base. Sans doublon : peut être relancé.

    python -m scripts.import_history            # cours (HISTORY_CSV du .env)
    python -m scripts.import_history --news     # + articles Sika Finance (NEWS_CSV du .env)
    python -m scripts.import_history --csv autre_fichier.csv
    python -m scripts.import_history --csv fusion.csv --replace   # remplace l'historique des titres du fichier
"""
import argparse

from app.config import setup_logging, settings
from app.database import SessionLocal, check_connection
from app.pipeline.loaders import load_news_csv, load_prices_csv, replace_history


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--csv", help="CSV de cours (défaut : HISTORY_CSV)")
    p.add_argument("--news", action="store_true", help="importe aussi les articles (NEWS_CSV)")
    p.add_argument("--replace", action="store_true",
                   help="supprime d'abord cours et fractionnements des titres présents dans le CSV (changement de base d'ajustement)")
    a = p.parse_args()
    if not check_connection():
        raise SystemExit("Connexion impossible à la base. Vérifiez DATABASE_URL puis lancez  python -m scripts.init_db")
    with SessionLocal() as db:
        csv_path = a.csv or settings.resolve(settings.history_csv)
        if a.replace:
            n_prices, n_actions = replace_history(db, csv_path)
            print(f"Remplacement : {n_prices} cours et {n_actions} fractionnement(s) supprimés avant import.")
        res = load_prices_csv(db, csv_path)
        print(f"Cours : {res.rows_stored} lignes pour {res.instruments} instruments")
        print("Qualité :", res.report.summary())
        if a.news:
            print(f"Articles : {load_news_csv(db, settings.resolve(settings.news_csv))} importés (sentiment calculé)")


if __name__ == "__main__":
    main()
