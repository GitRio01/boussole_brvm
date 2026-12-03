"""Client HTTP poli commun : robots.txt, pause entre requêtes, nouvelles tentatives (voir BaseScraper)."""
from __future__ import annotations

from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.scrapers.base import BaseScraper

MAX_ECHECS_CONSECUTIFS = 3   # au-delà, l'hôte est considéré injoignable pour le reste du lancement


class HoteInjoignable(requests.ConnectionError):
    """Levée sans attendre quand un site a déjà échoué plusieurs fois de suite (évite des minutes de délais perdus)."""


class Fetcher(BaseScraper):
    """BaseScraper sans collecte de cours : télécharge pages, flux et PDF poliment.

    Délai de 45 s (bceao.int et brvm.org sont lents), une seule nouvelle tentative, et un « disjoncteur » par hôte.
    """

    source_name = "http"
    timeout = 45

    def __init__(self) -> None:
        super().__init__()
        retry = Retry(total=1, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET",), respect_retry_after_header=True)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self._echecs: dict[str, int] = {}

    def get(self, url: str):
        host = urlparse(url).netloc
        if self._echecs.get(host, 0) >= MAX_ECHECS_CONSECUTIFS:
            raise HoteInjoignable(f"{host} ne répond pas (échecs répétés) : requête ignorée")
        try:
            resp = super().get(url)
        except (requests.Timeout, requests.ConnectionError):
            self._echecs[host] = self._echecs.get(host, 0) + 1
            raise
        self._echecs[host] = 0
        return resp

    def fetch_prices(self, ticker, start=None):  # pragma: no cover - non utilisé
        raise NotImplementedError
