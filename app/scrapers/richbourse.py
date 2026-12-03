"""Collecteur Richbourse (cours historiques + fractionnements).

Structure observée (audit du 21/11/2026, pages publiques) :
  * Historique : /common/variation/historique/{CODE}?page=N  (20 lignes/page, plus récent d'abord)
    colonnes : Date | Variation (%) | Valeur (FCFA) | Cours ajusté | Volume ajusté | Cours normal | Volume normal
    dates JJ/MM/AAAA, milliers séparés par une espace.
  * Fiche société : /common/apprendre/details-societe/{CODE} -> tableau des fractionnements
    (Date | Parité « 10 actions nouvelles pour 1 action ancienne » | Fichier).

On stocke le COURS NORMAL (brut, comme dans nos CSV) ; les fractionnements sont enregistrés dans
`operations_sur_titres` et l'ajustement est fait ensuite par `app.pipeline.adjust`.
Richbourse ne publie que la clôture : open/high/low restent vides.
Les conditions d'usage et robots.txt sont à respecter : `BaseScraper.get` refuse tout chemin interdit.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

from app.scrapers.base import BaseScraper

log = logging.getLogger(__name__)

BASE = "https://www.richbourse.com"
MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}


def parse_number(text: str) -> float | None:
    """'2 988 573 270' -> 2988573270.0 ; '4 040' -> 4040.0 ; '' -> None."""
    cleaned = re.sub(r"[^\d,.\-]", "", str(text).replace(",", "."))
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_french_date(text: str) -> date | None:
    """'26 Octobre 2026' ou '26/10/2026' -> date."""
    t = str(text).strip().lower()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1]))
    m = re.match(r"(\d{1,2})\s+([a-zéèêûô]+)\s+(\d{4})", t)
    if m and m[2] in MOIS:
        return date(int(m[3]), MOIS[m[2]], int(m[1]))
    return None


def _tables(html: str) -> list[tuple[list[str], list[list[str]]]]:
    soup = BeautifulSoup(html, "html.parser")
    result = []
    for table in soup.find_all("table"):
        header_cells = table.find("tr").find_all(["th", "td"]) if table.find("tr") else []
        headers = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)).lower() for c in header_cells]
        rows = []
        for tr in table.find_all("tr")[1:]:
            cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
            if cells:
                rows.append(cells)
        result.append((headers, rows))
    return result


def parse_history_html(html: str) -> pd.DataFrame:
    """Tableau des cours -> DataFrame(session_date, close, volume). Vide si le tableau est introuvable."""
    for headers, rows in _tables(html):
        if "date" in headers and "cours normal" in headers and "volume normal" in headers:
            i_date, i_close, i_vol = (headers.index(h) for h in ("date", "cours normal", "volume normal"))
            records = []
            for cells in rows:
                if len(cells) <= max(i_date, i_close, i_vol):
                    continue
                d, close, vol = parse_french_date(cells[i_date]), parse_number(cells[i_close]), parse_number(cells[i_vol])
                if d and close and close > 0:
                    records.append({"session_date": pd.Timestamp(d), "close": close, "volume": vol or 0})
            return pd.DataFrame(records, columns=["session_date", "close", "volume"])
    return pd.DataFrame(columns=["session_date", "close", "volume"])


_PARITE = re.compile(r"(\d+(?:[.,]\d+)?)\s+actions?\s+nouvelles?\s+pour\s+(\d+(?:[.,]\d+)?)\s+actions?\s+anciennes?", re.I)


def parse_splits_html(html: str) -> list[dict]:
    """Tableau des fractionnements -> [{'action_date': date, 'ratio': 10.0, 'note': texte}]."""
    result = []
    for headers, rows in _tables(html):
        if "date" in headers and any("parit" in h for h in headers):
            i_date = headers.index("date")
            i_par = next(i for i, h in enumerate(headers) if "parit" in h)
            for cells in rows:
                if len(cells) <= max(i_date, i_par):
                    continue
                d, m = parse_french_date(cells[i_date]), _PARITE.search(cells[i_par])
                if d and m:
                    new, old = float(m[1].replace(",", ".")), float(m[2].replace(",", "."))
                    if old > 0 and new > 0:
                        result.append({"action_date": d, "ratio": new / old, "note": cells[i_par]})
    return result


class RichbourseScraper(BaseScraper):
    source_name = "richbourse"

    def __init__(self, save_html_dir: str | Path | None = None) -> None:
        super().__init__()
        self.save_html_dir = Path(save_html_dir) if save_html_dir else None

    def _page(self, url: str, label: str) -> str:
        html = self.get(url).text
        if self.save_html_dir:  # aide au diagnostic : conserve le HTML brut reçu
            self.save_html_dir.mkdir(parents=True, exist_ok=True)
            (self.save_html_dir / f"{label}.html").write_text(html, encoding="utf-8")
        return html

    def fetch_prices(self, ticker: str, start: date | None = None, max_pages: int = 400) -> pd.DataFrame:
        """Cours bruts d'un titre depuis `start` (inclus). `ticker` = code Richbourse (SNTS) ou SNTS.SN."""
        code = ticker.split(".")[0].upper()
        frames: list[pd.DataFrame] = []
        for page in range(1, max_pages + 1):
            html = self._page(f"{BASE}/common/variation/historique/{code}?page={page}", f"{code}_historique_p{page}")
            chunk = parse_history_html(html)
            if chunk.empty:
                if page == 1:
                    log.warning("%s : aucun tableau de cours reconnu (structure de page modifiée ?)", code)
                break
            frames.append(chunk)
            if start and chunk["session_date"].min() <= pd.Timestamp(start):
                break  # on a remonté assez loin (les pages vont du plus récent au plus ancien)
        if not frames:
            return pd.DataFrame(columns=["session_date", "close", "volume"])
        out = pd.concat(frames).drop_duplicates("session_date").sort_values("session_date")
        if start:
            out = out[out["session_date"] >= pd.Timestamp(start)]
        return out.reset_index(drop=True)

    def fetch_splits(self, ticker: str) -> list[dict]:
        code = ticker.split(".")[0].upper()
        return parse_splits_html(self._page(f"{BASE}/common/apprendre/details-societe/{code}", f"{code}_fiche"))
