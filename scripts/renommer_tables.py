"""Renomme les tables existantes en français SANS perdre une ligne (ALTER TABLE ... RENAME).

    python -m scripts.renommer_tables --dry-run     # montre ce qui serait renommé
    python -m scripts.renommer_tables               # renomme
À lancer UNE FOIS, AVANT tout autre script après la mise à jour du code (sinon `init_db` créerait des tables vides
sous les nouveaux noms). Relançable : une table déjà renommée est ignorée ; si l'ancienne ET la nouvelle existent,
rien n'est touché et le conflit est signalé. Les clés étrangères, index et contraintes suivent la table (PostgreSQL).
Ensuite : `python -m scripts.init_db` crée les tables manquantes (obligations...).
"""
import argparse

from sqlalchemy import inspect, text

from app import database
from app.config import setup_logging

RENOMMAGES = {
    "instruments": "instruments_financiers",
    "corporate_actions": "operations_sur_titres",
    "market_prices": "cours_marche",
    "news_articles": "articles_actualites",
    "macro_indicators": "indicateurs_macro",
    "model_runs": "executions_modeles",
    "dividends": "dividendes",
    "paid_dividends": "dividendes_verses",
    "financial_statements": "etats_financiers_sika",
    "balance_sheets": "bilans",
    "collection_runs": "journal_collecte",
    "macro_observations": "observations_macro",
    "text_mentions": "mentions_textuelles",
    "bonds": "obligations",
    "bond_quotes": "cotations_obligations",
    "bond_payments": "paiements_obligations",
}


def renommer(engine, dry_run: bool = False) -> dict[str, list[str]]:
    existantes = set(inspect(engine).get_table_names())
    res = {"renommees": [], "deja_faites": [], "absentes": [], "conflits": []}
    ordre = []
    for ancien, nouveau in RENOMMAGES.items():
        if ancien in existantes and nouveau in existantes:
            res["conflits"].append(f"{ancien} -> {nouveau} (les deux existent)")
        elif ancien in existantes:
            ordre.append((ancien, nouveau))
        elif nouveau in existantes:
            res["deja_faites"].append(nouveau)
        else:
            res["absentes"].append(ancien)
    if not dry_run and ordre:
        with engine.begin() as conn:          # une seule transaction : tout ou rien
            for ancien, nouveau in ordre:
                conn.execute(text(f'ALTER TABLE "{ancien}" RENAME TO "{nouveau}"'))
    res["renommees"] = [f"{a} -> {n}" for a, n in ordre]
    return res


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if not database.check_connection():
        raise SystemExit(f"Connexion impossible à la base ({database.backend_name()}). Vérifiez DATABASE_URL dans .env")
    r = renommer(database.engine, a.dry_run)
    verbe = "à renommer" if a.dry_run else "renommées"
    for cle, titre in (("renommees", verbe), ("deja_faites", "déjà en français"), ("absentes", "absentes (créées par init_db)"),
                       ("conflits", "CONFLITS (non touchés)")):
        print(f"{titre} ({len(r[cle])}) : {', '.join(r[cle]) if r[cle] else '-'}")
    return 1 if r["conflits"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
