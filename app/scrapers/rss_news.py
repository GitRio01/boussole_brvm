"""Lecture de flux RSS d'actualités (Agence Ecofin, Financial Afrik...). Fonctionnel."""
from __future__ import annotations

import calendar
import hashlib
from datetime import datetime, timezone

import feedparser


def fetch_rss(url: str, source: str) -> list[dict]:
    """Retourne une liste d'articles normalisés (mêmes champs que la table articles_actualites)."""
    feed = feedparser.parse(url)
    result = []
    for item in feed.entries:
        link, title = item.get("link", ""), item.get("title", "").strip()
        if not link or not title:
            continue
        published = None
        if item.get("published_parsed"):
            published = datetime.fromtimestamp(
                calendar.timegm(item.published_parsed), tz=timezone.utc).replace(tzinfo=None)
        content = item.get("summary", "")
        result.append({
            "source": source, "url": link, "title": title, "content": content,
            "published_at": published,
            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        })
    return result
