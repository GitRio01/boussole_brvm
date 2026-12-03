"""Pages de rubrique Agence Ecofin enregistrées à la main (le site refuse les robots : 403).

Chaque article d'une page de liste donne : lien, titre, chapeau (résumé) et rubrique. La date n'est pas
affichée : elle se lit dans le lien (/actualites-finance/1811-143537-... = 18/11, article n° 143537) ;
l'année est déduite : la plus récente qui ne soit pas dans le futur.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE = "https://www.agenceecofin.com/"
_URL_DATE = re.compile(r"/(\d{2})(\d{2})-\d+-")


def date_from_url(url: str, today: date | None = None) -> datetime | None:
    m = _URL_DATE.search(url)
    if not m:
        return None
    day, month, today = int(m.group(1)), int(m.group(2)), today or date.today()
    for year in (today.year, today.year - 1):
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if d <= today:
            return datetime(d.year, d.month, d.day)
    return None


def parse_section_page(html: str, today: date | None = None) -> list[dict]:
    """Page de rubrique Ecofin -> articles normalisés (liste vide si ce n'est pas une page Ecofin)."""
    soup, out, seen = BeautifulSoup(html, "html.parser"), [], set()
    for art in soup.select("div.aidanews2_k2_art"):
        a = art.select_one("p.aidanews2_k2_title a") or art.select_one("a.aidanews2_k2_title")
        if not a or not a.get("href"):
            continue
        url = urljoin(BASE, a["href"])
        title = " ".join(a.get_text(" ", strip=True).split()).replace("\xa0", " ")
        if not title or url in seen:
            continue
        seen.add(url)
        summary = art.select_one(".aidanews2_k2_text")
        content = " ".join((summary.get_text(" ", strip=True) if summary else "").split()).replace("\xa0", " ")
        cat = art.select_one(".aidanews2_k2_category")
        out.append({"source": "agence_ecofin", "url": url, "title": title, "content": content,
                    "published_at": date_from_url(url, today), "section": cat.get_text(strip=True) if cat else None,
                    "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()})
    return out
