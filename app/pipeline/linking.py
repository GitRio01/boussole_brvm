"""Rattache articles et documents aux titres cotés (table mentions_textuelles + colonne `ticker`).

Pensé pour Supabase : lectures par petits paquets (texte des documents tronqué côté serveur), écritures groupées
(une requête par paquet, pas une par texte), nouvelle tentative si la connexion est coupée.
"""
from __future__ import annotations

import logging
import time
from collections import Counter

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.models import Document, Instrument, NewsArticle, TextMention
from app.nlp import companies

log = logging.getLogger(__name__)
CHUNK = {"article": 200, "document": 40}
MAX_CHARS = 30_000     # un avis ou rapport cite sa société dès les premières pages
RETRIES = 3


def _code_map(db: Session) -> dict[str, str]:
    """code BRVM (« SNTS ») -> ticker en base (« SNTS.sn »). Seuls les codes présents en base sont liés."""
    rows = db.execute(select(Instrument.code, Instrument.ticker)).all()
    db.commit()
    return {c: t for c, t in rows}


def link_text(title: str | None, body: str | None, company: str | None = None) -> tuple[Counter, set[str]]:
    """Citations par code + codes cités dans le titre (ou désignés par le champ « société » de Sika)."""
    in_title: set[str] = set()
    mentions = companies.find_mentions(title)
    in_title.update(mentions)
    by_company = companies.company_to_code(company)
    if by_company:
        mentions[by_company] += 1
        in_title.add(by_company)
    mentions.update(companies.find_mentions((body or "")[:MAX_CHARS]))
    return mentions, in_title


def _read(db: Session, kind: str, ids: list[int]) -> dict[int, tuple[Counter, set[str]]]:
    if kind == "article":
        rows = db.execute(select(NewsArticle.id, NewsArticle.title, func.substr(NewsArticle.content, 1, MAX_CHARS))
                          .where(NewsArticle.id.in_(ids))).all()
        out = {i: link_text(t, c) for i, t, c in rows}
    else:
        rows = db.execute(select(Document.id, Document.title, Document.company, func.substr(Document.text, 1, MAX_CHARS))
                          .where(Document.id.in_(ids))).all()
        out = {i: link_text(t, x, comp) for i, t, comp, x in rows}
    db.commit()     # libère la connexion avant le calcul
    return out


def _store(db: Session, kind: str, model, results: dict[int, tuple[Counter, set[str]]],
           codes: dict[str, str]) -> tuple[int, int]:
    ids = list(results)
    mention_rows, ticker_rows, n_main = [], [], 0
    for ref_id in ids:
        mentions, in_title = results[ref_id]
        mentions = Counter({c: n for c, n in mentions.items() if c in codes})
        main = companies.dominant(mentions, in_title)
        for code, n in mentions.items():
            mention_rows.append({"kind": kind, "ref_id": ref_id, "ticker": codes[code], "n_mentions": n,
                                 "in_title": code in in_title, "is_main": code == main})
        ticker_rows.append({"id": ref_id, "ticker": codes[main] if main else None})
        n_main += bool(main)
    db.execute(delete(TextMention).where(TextMention.kind == kind, TextMention.ref_id.in_(ids)))
    if mention_rows:
        db.execute(insert(TextMention), mention_rows)
    db.execute(update(model), ticker_rows)       # mise à jour groupée par clé primaire
    db.commit()
    return len(mention_rows), n_main


def _with_retry(db: Session, fn):
    for attempt in range(1, RETRIES + 1):
        try:
            return fn()
        except (OperationalError, DBAPIError) as err:
            db.rollback()
            if attempt == RETRIES:
                raise
            log.warning("Connexion coupée (%s), nouvelle tentative %d/%d", type(err).__name__, attempt, RETRIES)
            time.sleep(2 * attempt)


def link_all(db: Session, progress=None, only_new: bool = False) -> dict:
    """Recalcule les liaisons (idempotent). `progress(kind, faits, total)` est appelé après chaque paquet.

    only_new=True (collecte quotidienne) : ne traite que les textes sans aucune citation enregistrée, c'est-à-dire les
    nouveaux et ceux restés sans société (un PDF scanné lu plus tard par l'OCR, par exemple, est donc repris).
    Après une modification du dictionnaire des sociétés, relancer sans only_new (scripts.link_tickers).
    """
    codes = _code_map(db)
    stats = {"articles": 0, "articles_lies": 0, "documents": 0, "documents_lies": 0, "mentions": 0}
    for kind, model in (("article", NewsArticle), ("document", Document)):
        def list_ids():
            q = select(model.id).order_by(model.id)
            if only_new:
                q = q.where(model.id.not_in(select(TextMention.ref_id).where(TextMention.kind == kind)))
            return list(db.scalars(q))

        ids = _with_retry(db, list_ids)
        db.commit()
        size = CHUNK[kind]
        for i in range(0, len(ids), size):
            chunk = ids[i:i + size]

            def work():
                return _store(db, kind, model, _read(db, kind, chunk), codes)

            n_rows, n_main = _with_retry(db, work)
            stats[kind + "s"] += len(chunk)
            stats[kind + "s_lies"] += n_main
            stats["mentions"] += n_rows
            if progress:
                progress(kind, min(i + size, len(ids)), len(ids))
    return stats
