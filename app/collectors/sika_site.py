"""Lecteurs des pages publiques de Sika Finance : actualités, communiqués de sociétés, dividendes.

Les sélecteurs ont été établis sur des pages enregistrées le 20-21/11/2026 (voir tests/fixtures).
Si le site change de structure, les fonctions renvoient une liste vide (jamais d'exception) et le
journal de collecte le signale : on corrige alors le sélecteur concerné.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.scrapers.richbourse import parse_french_date, parse_number

BASE = "https://www.sikafinance.com"
URL_NEWS = f"{BASE}/marches/actualites_bourse_brvm"
URL_COMMUNIQUES = f"{BASE}/marches/communiques_brvm"
URL_DIVIDENDS = f"{BASE}/marches/dividendes"


def absolute(href: str) -> str:
    """Les pages en ligne donnent des liens relatifs (/docs/x.pdf) ; les pages enregistrées des liens absolus."""
    return urljoin("https://www.sikafinance.com/", href.strip())


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else ""


def parse_news_list(html: str) -> list[dict]:
    """<li class="news-item"> : titre (lien), résumé (.news-chapeau), date ISO (<time datetime>)."""
    soup, out = BeautifulSoup(html, "html.parser"), []
    for li in soup.select("li.news-item"):
        link = next((a for a in li.find_all("a", href=True)
                     if "news-thumb" not in (a.get("class") or []) and _text(a)), None)
        if not link:
            continue
        t = li.find("time")
        published = None
        if t and t.get("datetime"):
            try:
                published = datetime.fromisoformat(t["datetime"])
            except ValueError:
                published = None
        out.append({"source": "sika_finance", "url": absolute(link["href"]), "title": _text(link),
                    "content": _text(li.select_one(".news-chapeau")), "published_at": published,
                    "section": "actualites_marche"})
    return out


def parse_communiques(html: str) -> list[dict]:
    """Tableau Date | Publication ; le lien de la ligne pointe vers le PDF du communiqué."""
    soup, out = BeautifulSoup(html, "html.parser"), []
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cells, a = tr.find_all("td"), tr.find("a", href=True)
            if len(cells) < 2 or not a:
                continue
            d = parse_french_date(_text(cells[0]))
            title = _text(cells[1])
            if not d or not title:
                continue
            company = title.split(" : ", 1)[0].strip() if " : " in title else None
            out.append({"source": "sika_finance", "doc_type": "communique_societe", "url": absolute(a["href"]),
                        "title": title, "company": company, "published_at": datetime(d.year, d.month, d.day)})
    return out


def parse_dividends(html: str) -> list[dict]:
    """Tableau #tblDiv2 : société | Div. AAAA | Rend. AAAA | ... -> une ligne par (société, année).

    Les noms de société sont tronqués par Sika (« AFRICA GLOBAL LOGIST ») : le rapprochement avec le
    ticker se fera à l'étape 4 (association sociétés ↔ titres)."""
    soup, out = BeautifulSoup(html, "html.parser"), []
    table = soup.find("table", id="tblDiv2")
    if not table:
        return out
    rows = table.find_all("tr")
    heads = [_text(c) for c in rows[0].find_all(["th", "td"])] if rows else []
    years = {i: int(m.group(1)) for i, h in enumerate(heads) if (m := re.match(r"Div\.\s*(\d{4})", h))}
    for tr in rows[1:]:
        c = [_text(td) for td in tr.find_all("td")]
        if not c or not c[0]:
            continue
        for i, year in years.items():
            amount = parse_number(c[i]) if i < len(c) else None
            yld = parse_number(c[i + 1]) if i + 1 < len(c) else None
            if amount is None:
                continue
            key = hashlib.sha256(f"{c[0]}|{year}".encode()).hexdigest()
            out.append({"key": key, "company": c[0], "year": year, "amount": amount, "yield_pct": yld})
    return out
