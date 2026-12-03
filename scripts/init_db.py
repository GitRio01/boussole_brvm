"""Crée les tables dans la base configurée (DATABASE_URL).

    python -m scripts.init_db            # crée les tables manquantes (sans toucher aux données)
    python -m scripts.init_db --reset    # SUPPRIME puis recrée toutes les tables (dev uniquement)
"""
import argparse

from app import database, models  # noqa: F401  (l'import enregistre les modèles dans Base.metadata)
from app.config import setup_logging, settings


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reset", action="store_true", help="supprime toutes les tables avant de les recréer")
    a = p.parse_args()
    if not database.check_connection():
        raise SystemExit(f"Connexion impossible à la base ({database.backend_name()}). Vérifiez DATABASE_URL dans .env")
    if a.reset:
        if settings.environment == "prod":
            raise SystemExit("--reset est interdit quand ENVIRONMENT=prod.")
        database.Base.metadata.drop_all(database.engine)
        print("Tables supprimées.")
    database.Base.metadata.create_all(database.engine)
    print(f"Schéma prêt sur {database.backend_name()} : {', '.join(database.Base.metadata.tables)}")


if __name__ == "__main__":
    main()
