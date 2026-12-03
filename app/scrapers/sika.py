"""Connecteur Sika Finance — À DÉVELOPPER À L'ÉTAPE 2.

Les articles Sika Finance déjà collectés sont disponibles dans data/raw/sikafinance_articles.csv
et se chargent avec `scripts.import_history --news`. Ce connecteur servira à la collecte
incrémentale en ligne, après audit de la structure réelle des pages et de leurs conditions d'usage.
"""
from app.scrapers.base import BaseScraper


class SikaFinanceScraper(BaseScraper):
    source_name = "sika_finance"

    def fetch_prices(self, ticker, start=None):
        raise NotImplementedError("Connecteur Sika Finance : étape 2 (après audit de la source).")
