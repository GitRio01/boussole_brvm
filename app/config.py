"""Configuration centrale de l'application.

Toutes les valeurs viennent de variables d'environnement ou du fichier `.env`
situé à la racine de `platform_brvm_ia/`.

Correction par rapport à l'existant : le fichier `.env` est cherché par chemin
ABSOLU. Avec un chemin relatif (`env_file=".env"`), le fichier n'était trouvé que
si on lançait la commande depuis le bon dossier ; dans l'ancien `brvm_backend`,
la variable BRVM_DATABASE_PATH n'était même jamais appliquée (database.py lisait
l'environnement avant que settings.py ne charge le `.env`).
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Racine du projet = dossier `platform_brvm_ia/` (parent du dossier `app/`).
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Paramètres typés. Chaque champ peut être surchargé par une variable d'environnement
    du même nom en MAJUSCULES (ex. DATABASE_URL)."""

    app_name: str = "Boussole BRVM"
    environment: str = "dev"  # dev | prod
    log_level: str = "INFO"

    # --- Base de données ---------------------------------------------------
    # PostgreSQL en usage normal. Le repli SQLite sert uniquement au développement
    # rapide et aux tests ; /health indique quel moteur est réellement utilisé.
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'brvm_dev.sqlite3').as_posix()}"

    # --- Données existantes réutilisées -------------------------------------
    # Chemins relatifs = relatifs à PROJECT_ROOT. Par défaut on pointe vers les CSV
    # déjà collectés dans le dossier parent (brvm_prediction/data/raw).
    history_csv: str = "../data/raw/brvm_historique_complet.csv"
    news_csv: str = "../data/raw/sikafinance_articles.csv"

    # --- Collecte web (étape 2) ---------------------------------------------
    request_timeout: int = 60
    request_delay_seconds: float = 2.0
    scraper_user_agent: str = "BRVM-ResearchBot/0.1 (usage académique)"
    # Flux RSS d'actualités (séparés par des virgules). Adresses relevées dans les pages des sites.
    rss_feeds: str = ("https://www.financialafrik.com/feed/")
    # Agence Ecofin renvoie 403 aux robots : ses flux sont retirés (voir README).
    tesseract_cmd: str = ""             # chemin de tesseract.exe si absent du PATH (OCR des PDF scannés)
    ocr_max_pages: int = 30             # pages lues par OCR et par PDF (l'OCR est lent)
    ocr_dpi: int = 300
    document_max_chars: int = 300_000   # texte conservé par PDF
    document_max_mb: int = 25           # PDF plus gros : ignoré

    # --- Machine learning ----------------------------------------------------
    model_dir: str = "artifacts/models"
    min_training_rows: int = 200  # en dessous, un modèle ML n'a aucun sens statistique

    # --- API ------------------------------------------------------------------
    # Origines autorisées pour le front React (Vite = 5173). Séparées par des virgules.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    @property
    def rss_feed_list(self) -> list[str]:
        return [u.strip() for u in self.rss_feeds.split(",") if u.strip()]

    # -- Aides ----------------------------------------------------------------
    def resolve(self, path: str) -> Path:
        """Transforme un chemin de configuration en chemin absolu (relatif à PROJECT_ROOT)."""
        p = Path(path)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    @property
    def model_path(self) -> Path:
        return self.resolve(self.model_dir)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Instance unique (mise en cache) : évite de relire le `.env` à chaque appel."""
    return Settings()


settings = get_settings()


def setup_logging() -> None:
    """Configure un format de log lisible (utilisé par l'API et les scripts)."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
