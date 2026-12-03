"""Flux RSS d'actualités (Financial Afrik, Agence Ecofin) -> table news_articles."""
from __future__ import annotations

import calendar
import hashlib
import logging
from datetime import datetime, timezone

import feedparser
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)


def _plain(html: str) -> str:
    return " ".join(BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True).split())


def parse_feed(xml: bytes | str, source: str) -> list[dict]:
    """Flux RSS/Atom -> articles normalisés. Texte intégral (content:encoded) si le flux le fournit."""
    feed = feedparser.parse(xml)
    out = []
    for e in feed.entries:
        url, title = e.get("link", ""), _plain(e.get("title", ""))
        if not url or not title:
            continue
        body = e.content[0].value if e.get("content") else e.get("summary", "")
        published = None
        if e.get("published_parsed"):
            published = datetime.fromtimestamp(calendar.timegm(e.published_parsed), tz=timezone.utc).replace(tzinfo=None)
        content = _plain(body)
        tags = [t.get("term") for t in e.get("tags", []) if t.get("term")]
        out.append({"source": source, "url": url, "title": title, "content": content, "published_at": published,
                    "section": (tags[0] if tags else None),
                    "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()})
    return out


def source_name(feed_url: str) -> str:
    return "agence_ecofin" if "ecofin" in feed_url else "financial_afrik" if "financialafrik" in feed_url else "rss"


def fetch_feed(fetcher, feed_url: str) -> list[dict]:
    """Télécharge un flux avec le client poli (robots.txt, pause, nouvelles tentatives) puis l'analyse."""
    return parse_feed(fetcher.get(feed_url).content, source_name(feed_url))
