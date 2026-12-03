"""Chargement des données dans la base (ETL : CSV -> validation -> upsert).

Idempotent : relancer l'import ne crée aucun doublon (UPSERT sur la clé
(instrument_id, session_date) pour les cours, sur l'URL pour les articles).
Fonctionne à l'identique sur PostgreSQL et SQLite.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Instrument, MarketPrice, NewsArticle, utcnow
from app.nlp.sentiment import SENTIMENT_MODEL, score_sentiment
from app.pipeline.validation import (QualityReport, clean_prices, infer_instrument_type, normalize_ticker,
                                     split_ticker)

log = logging.getLogger(__name__)
MAX_SQL_PARAMS = 30000  # sous la limite de SQLite (32 766) et de PostgreSQL (65 535)


@dataclass
class LoadResult:
    rows_stored: int
    instruments: int
    report: QualityReport


def _insert_for(session: Session):
    """Retourne la fonction `insert` propre au moteur (elle seule offre ON CONFLICT)."""
    name = session.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover
        raise NotImplementedError(f"Moteur non géré pour l'upsert : {name}")
    return insert


def _records(frame: pd.DataFrame) -> list[dict]:
    """DataFrame -> liste de dicts avec NaN remplacés par None (NULL en base)."""
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def ensure_instruments(session: Session, tickers: list[str]) -> dict[str, int]:
    """Crée les instruments manquants et retourne {ticker: id}."""
    existing = {t: i for t, i in session.execute(select(Instrument.ticker, Instrument.id))}
    for ticker in tickers:
        if ticker not in existing:
            code, country = split_ticker(ticker)
            inst = Instrument(ticker=ticker, code=code, country=country,
                              instrument_type=infer_instrument_type(ticker))
            session.add(inst)
            session.flush()  # obtient l'id sans valider la transaction
            existing[ticker] = inst.id
    return existing


def upsert_prices(session: Session, frame: pd.DataFrame, source: str, reference_rows: int = 0, variations: dict | None = None) -> int:
    """Insère ou met à jour les cours (frame = sortie de `clean_prices`).

    `reference_rows` : nombre de premières séances de chaque titre servant UNIQUEMENT de base au calcul
    de la variation (collecte incrémentale) ; elles ne sont pas réécrites.
    `variations` : {ticker: variation %} imposées quand le cadre ne contient que la séance du jour (collecte en direct).
    """
    df = frame.copy()
    ids = ensure_instruments(session, sorted(df["ticker"].unique()))
    # Variation en % calculée titre par titre sur les séances consécutives.
    df["variation"] = df.groupby("ticker")["close"].pct_change() * 100
    if variations:
        imposee = df["ticker"].map(variations)
        df["variation"] = df["variation"].where(df["variation"].notna(), imposee)
    if reference_rows:
        df = df.sort_values(["ticker", "session_date"])
        df = df[df.groupby("ticker").cumcount() >= reference_rows]
        if df.empty:
            return 0
    df["instrument_id"] = df["ticker"].map(ids)
    df["session_date"] = df["session_date"].dt.date
    df["volume"] = df["volume"].astype("int64")
    df["source"] = source
    df["collected_at"] = utcnow()
    cols = ["instrument_id", "session_date", "open", "high", "low", "close",
            "volume", "variation", "source", "collected_at"]
    records = _records(df[cols])

    insert = _insert_for(session)
    table = MarketPrice.__table__
    chunk = max(1, MAX_SQL_PARAMS // len(cols))  # lignes par lot, selon le nombre de colonnes
    for start in range(0, len(records), chunk):
        stmt = insert(table).values(records[start:start + chunk])
        update = {c: stmt.excluded[c] for c in cols if c not in ("instrument_id", "session_date")}
        session.execute(stmt.on_conflict_do_update(
            index_elements=["instrument_id", "session_date"], set_=update))
    session.commit()
    return len(records)


def load_prices_csv(session: Session, path: str | Path, source: str | None = None) -> LoadResult:
    """Importe un CSV de cours (schéma : Date, Open, High, Low, Close, Volume, ticker, date_parsed)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"CSV introuvable : {path}")
    raw = pd.read_csv(path)
    clean, report = clean_prices(raw)
    log.info("Qualité : %s", report.summary())
    stored = upsert_prices(session, clean, source or path.name)
    return LoadResult(stored, clean["ticker"].nunique(), report)


def load_news_csv(session: Session, path: str | Path, source: str = "sika_finance") -> int:
    """Importe les articles (colonnes : titre, date, contenu, section, url) et calcule le sentiment."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"CSV introuvable : {path}")
    df = pd.read_csv(path)
    df = df.dropna(subset=["titre", "url"]).drop_duplicates("url", keep="last")
    published = pd.to_datetime(df["date"], errors="coerce", utc=True).dt.tz_localize(None)
    rows = []
    for row, pub in zip(df.to_dict("records"), published):
        content = str(row.get("contenu") or "")
        rows.append({
            "source": source,
            "url": str(row["url"])[:1000],
            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "title": str(row["titre"])[:500],
            "content": content,
            "section": (str(row["section"])[:100] if pd.notna(row.get("section")) else None),
            "published_at": None if pd.isna(pub) else pub.to_pydatetime(),
            "ticker": None,  # association article -> titre : étape 4 (enrichissement)
            # Le titre pèse autant que le corps : on score les deux ensemble.
            "sentiment": score_sentiment(f"{row['titre']}. {content}"),
            "sentiment_model": SENTIMENT_MODEL,
        })
    if not rows:
        return 0
    insert = _insert_for(session)
    stmt = insert(NewsArticle.__table__).values(rows)
    update = {c: stmt.excluded[c] for c in ("title", "content", "content_hash", "section",
                                             "published_at", "sentiment", "sentiment_model")}
    session.execute(stmt.on_conflict_do_update(index_elements=["url"], set_=update))
    session.commit()
    return len(rows)


def upsert_corporate_actions(session: Session, ticker: str, actions: list[dict], source: str) -> int:
    """Enregistre des fractionnements [{'action_date', 'ratio', 'note'}] (idempotent)."""
    from app.models import CorporateAction  # import local : évite un cycle au chargement

    ids = ensure_instruments(session, [normalize_ticker(ticker)])
    inst_id = ids[normalize_ticker(ticker)]
    count = 0
    for a in actions:
        existing = session.scalar(select(CorporateAction).where(
            CorporateAction.instrument_id == inst_id, CorporateAction.action_date == a["action_date"],
            CorporateAction.kind == "split"))
        if existing:
            existing.ratio, existing.source, existing.note = a["ratio"], source, a.get("note")
        else:
            session.add(CorporateAction(instrument_id=inst_id, action_date=a["action_date"], kind="split",
                                        ratio=a["ratio"], source=source, note=a.get("note")))
        count += 1
    session.commit()
    return count


def replace_history(session: Session, path: str | Path) -> tuple[int, int]:
    """Supprime cours et fractionnements des titres présents dans le CSV (avant ré-import).

    À utiliser quand la BASE D'AJUSTEMENT des cours change (ex. historique re-téléchargé après un
    nouveau fractionnement) : mélanger deux bases fausserait les rendements.
    Retourne (cours supprimés, fractionnements supprimés).
    """
    from sqlalchemy import delete

    from app.models import CorporateAction

    clean, _ = clean_prices(pd.read_csv(path))
    ids = [i for i in ensure_instruments(session, sorted(clean["ticker"].unique())).values()]
    n_actions = session.execute(delete(CorporateAction).where(CorporateAction.instrument_id.in_(ids))).rowcount
    n_prices = session.execute(delete(MarketPrice).where(MarketPrice.instrument_id.in_(ids))).rowcount
    session.commit()
    return n_prices, n_actions


def upsert_articles(session: Session, rows: list[dict]) -> int:
    """Insère/met à jour des articles déjà normalisés (clé : url). Retourne le nombre d'articles NOUVEAUX."""
    clean = []
    for r in rows:
        if not r.get("url") or not r.get("title"):
            continue
        content = r.get("content") or ""
        clean.append({
            "source": r["source"], "url": r["url"][:1000], "title": r["title"][:500], "content": content,
            "content_hash": r.get("content_hash") or hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "section": (r.get("section") or None) and r["section"][:100], "published_at": r.get("published_at"),
            "ticker": r.get("ticker"),
            "sentiment": score_sentiment(f"{r['title']}. {content}"), "sentiment_model": SENTIMENT_MODEL,
        })
    clean = list({r["url"]: r for r in clean}.values())  # une seule ligne par url dans un même lot
    if not clean:
        return 0
    insert = _insert_for(session)
    known: set[str] = set()
    for start in range(0, len(clean), 500):
        urls = [r["url"] for r in clean[start:start + 500]]
        known.update(session.scalars(select(NewsArticle.url).where(NewsArticle.url.in_(urls))))
    for start in range(0, len(clean), 500):
        stmt = insert(NewsArticle.__table__).values(clean[start:start + 500])
        update = {c: stmt.excluded[c] for c in ("title", "content", "content_hash", "section", "published_at",
                                                 "sentiment", "sentiment_model")}
        session.execute(stmt.on_conflict_do_update(index_elements=["url"], set_=update))
    session.commit()
    return sum(1 for r in clean if r["url"] not in known)   # articles NOUVEAUX (les autres sont mis à jour)


def upsert_macro(session: Session, rows: list[dict], source: str = "bceao", doc_url: str | None = None) -> int:
    """Insère/met à jour des observations macro (clé : série + date). Retourne le nombre de NOUVELLES observations."""
    from app.models import MacroObservation

    clean = {}
    for r in rows:
        clean[(r["series"], r["obs_date"])] = {
            "series": r["series"], "obs_date": r["obs_date"], "period_start": r.get("period_start"),
            "value": float(r["value"]), "unit": r.get("unit", "%"), "source": source, "doc_url": doc_url}
    if not clean:
        return 0
    series = {k[0] for k in clean}
    known = set(session.execute(select(MacroObservation.series, MacroObservation.obs_date)
                                .where(MacroObservation.series.in_(series))).all())
    values = list(clean.values())
    insert = _insert_for(session)
    step = max(1, MAX_SQL_PARAMS // 8)
    for start in range(0, len(values), step):
        stmt = insert(MacroObservation.__table__).values(values[start:start + step])
        session.execute(stmt.on_conflict_do_update(index_elements=["series", "obs_date"],
                                                   set_={c: stmt.excluded[c] for c in ("value", "unit", "period_start", "doc_url")}))
    session.commit()
    return sum(1 for k in clean if k not in known)


def upsert_financials(db, ticker: str, rows: list[dict], source: str = "sika_finance") -> int:
    """Insère ou met à jour (ticker, exercice). Renvoie le nombre de lignes créées ou modifiées."""
    from sqlalchemy import select

    from app.models import FinancialStatement

    known = {f.year: f for f in db.scalars(select(FinancialStatement).where(FinancialStatement.ticker == ticker))}
    changed = 0
    for r in rows:
        values = {k: r.get(k) for k in ("revenue", "revenue_label", "net_income", "eps", "dividend_ps")}
        old = known.get(r["year"])
        if old is None:
            db.add(FinancialStatement(ticker=ticker, year=r["year"], source=source, **values))
            changed += 1
        elif any(getattr(old, k) != v for k, v in values.items()):
            for k, v in values.items():
                setattr(old, k, v)
            changed += 1
    db.commit()
    return changed
