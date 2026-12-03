r"""Corrige les « — » de la colonne Var. jour : renseigne la variation des séances écrites à la clôture par la collecte en direct.

    python -m scripts.reparer_variations
"""
from app.collectors.live import reparer_variations
from app.config import setup_logging
from app.database import SessionLocal, check_connection


def main() -> int:
    setup_logging()
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL.")
        return 2
    with SessionLocal() as db:
        n = reparer_variations(db)
    print(f"{n} variation(s) corrigée(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
