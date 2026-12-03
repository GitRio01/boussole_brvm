"""Diagnostic de l'installation : Python, paquets, configuration, base, fichiers de données.

    python -m scripts.check_env
"""
import importlib
import sys

PACKAGES = ["fastapi", "uvicorn", "sqlalchemy", "psycopg", "pydantic_settings", "pandas", "numpy",
            "sklearn", "xgboost", "joblib", "requests", "bs4", "feedparser", "apscheduler", "pytest", "httpx"]


def main() -> int:
    problems = 0
    print(f"Python {sys.version.split()[0]}  ({sys.executable})")
    for name in PACKAGES:
        try:
            mod = importlib.import_module(name)
            print(f"  [OK]  {name:18s} {getattr(mod, '__version__', '')}")
        except ImportError:
            print(f"  [KO]  {name:18s} manquant  ->  pip install -r requirements.txt")
            problems += 1
    from app import database
    from app.config import PROJECT_ROOT, settings
    print(f"\nProjet : {PROJECT_ROOT}")
    print(f".env présent : {(PROJECT_ROOT / '.env').exists()}")
    safe_url = database.normalize_database_url(settings.database_url)
    if "@" in safe_url:  # masque le mot de passe à l'affichage
        scheme, rest = safe_url.split("://", 1)
        safe_url = f"{scheme}://***:***@{rest.split('@', 1)[1]}"
    print(f"Base : {safe_url}")
    if database.check_connection():
        print(f"  [OK]  connexion {database.backend_name()}")
    else:
        print("  [KO]  connexion impossible (PostgreSQL démarré ? DATABASE_URL correcte ?)")
        problems += 1
    for label, path in (("cours", settings.history_csv), ("articles", settings.news_csv)):
        p = settings.resolve(path)
        print(f"  [{'OK' if p.exists() else 'KO'}]  CSV {label} : {p}")
        problems += 0 if p.exists() else 1
    print("\nTout est prêt." if not problems else f"\n{problems} problème(s) à corriger.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
