r"""Relit la page Sika UNE fois et réécrit la séance du jour (cours, haut, bas, volume et variation de Sika) dans cours_marche.

    python -m scripts.ecrire_seance

Utile après la fermeture (15:30) pour corriger une séance écrite par une ancienne version ; la collecte de 17 h la confirme ensuite.
"""
from datetime import datetime, timezone

from app.collectors.http import Fetcher
from app.collectors.live import URL_QUOTES, close_session, parse_all
from app.config import setup_logging
from app.database import SessionLocal, check_connection


def main() -> int:
    setup_logging()
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL.")
        return 2
    fetcher = Fetcher()
    fetcher.timeout = 20
    quotes = parse_all(fetcher.get(URL_QUOTES).text)
    if not quotes:
        print("Aucune cotation lue sur la page (structure changée ?).")
        return 1
    jour = datetime.now(timezone.utc).date()
    with SessionLocal() as db:
        n = close_session(db, quotes, jour)
    print(f"{len(quotes)} cotations lues, {n} séance(s) du {jour} écrite(s) dans cours_marche.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
