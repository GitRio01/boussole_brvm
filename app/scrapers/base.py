"""Socle commun des collecteurs web.

Améliorations par rapport au socle de départ : nouvelles tentatives automatiques avec attente
croissante (erreurs 429/5xx), respect de robots.txt, temporisation entre requêtes.
Les connecteurs concrets (Sika Finance, Richbourse) sont développés à l'étape 2 après audit des
pages réelles ; on ne contourne aucune protection anti-bot.
"""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from datetime import date
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.config import settings

log = logging.getLogger(__name__)


class BaseScraper(ABC):
    source_name = "unknown"

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers["User-Agent"] = settings.scraper_user_agent
        retry = Retry(total=3, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET",), respect_retry_after_header=True)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self._robots: dict[str, RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        """Vrai si robots.txt du site autorise ce chemin (et si robots.txt est lisible)."""
        host = urlparse(url)
        base = f"{host.scheme}://{host.netloc}"
        if base not in self._robots:
            parser = RobotFileParser(f"{base}/robots.txt")
            try:
                resp = self.session.get(f"{base}/robots.txt", timeout=settings.request_timeout)
                parser.parse(resp.text.splitlines() if resp.ok else [])
                self._robots[base] = parser
            except requests.RequestException:
                self._robots[base] = None  # inaccessible : on reste prudent côté fréquence, pas bloquant
        parser = self._robots[base]
        return True if parser is None else parser.can_fetch(settings.scraper_user_agent, url)

    def get(self, url: str) -> requests.Response:
        if not self.allowed(url):
            raise PermissionError(f"robots.txt interdit la collecte de {url}")
        time.sleep(settings.request_delay_seconds)  # politesse : jamais de rafale de requêtes
        response = self.session.get(url, timeout=getattr(self, "timeout", None) or settings.request_timeout)
        response.raise_for_status()
        return response

    @abstractmethod
    def fetch_prices(self, ticker: str, start: date | None = None):
        """Retourne les cours d'un titre depuis `start` (DataFrame au schéma de validate_prices)."""
        raise NotImplementedError
