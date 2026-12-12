"""Cours quotidiens via l'API de Sika Finance (même appel que scripts/download_sika_history.py).

La base est la série FUSIONNÉE (clôtures ajustées Richbourse + Sika, voir scripts/merge_sources.py), pas du Sika brut.
Garde-fou « changement de base » : si le dernier cours en base diffère de celui que Sika renvoie pour la même séance :
  * écart modéré (≤ REBASE_MAX, typiquement un ajustement de dividende) : les nouveaux cours Sika sont RECALÉS sur la base
    existante (facteur = cours en base / cours Sika de la séance commune), comme le fait merge_sources ;
  * écart important (fractionnement, opération sur capital) : on N'AJOUTE PAS de nouveaux cours, le titre est signalé.
"""
from __future__ import annotations

import copy
import logging
import time
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.models import Instrument, MarketPrice
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from scripts.download_sika_history import INDICES, SECURITIES, candidates, get_full_history

log = logging.getLogger(__name__)
LOOKBACK_DAYS = 10
REBASE_TOLERANCE = 0.02   # écart relatif toléré sur le dernier cours commun
REBASE_MAX = 0.15         # au-delà : opération sur titres (pas un simple ajustement), on ne recale pas


def sika_ticker_for(db_ticker: str) -> str | None:
    """'ABJC.CI' (base) -> 'ABJC.ci' (API Sika). None si le code n'est pas connu de Sika."""
    code = db_ticker.split(".")[0].upper()
    if code not in SECURITIES and code not in INDICES:
        return None
    return next((c for c in candidates(code) if c.upper() == db_ticker.upper()), None)


def _un_titre(db: Session, session, inst_id: int, db_ticker: str, today: date, dry_run: bool, bilan: dict) -> None:
    sika_t = sika_ticker_for(db_ticker)
    if not sika_t:
        bilan["inconnus"].append(db_ticker)
        return
    # Référence = dernière séance CONFIRMÉE (hors relevés en direct) : les lignes « sika_live » ne sont que des clôtures provisoires, que la
    # collecte officielle doit remplacer. Sinon elles restent à vie (clôture provisoire, volume partiel, échelle non ajustée des dividendes).
    last = db.scalar(select(func.max(MarketPrice.session_date)).where(
        MarketPrice.instrument_id == inst_id, or_(MarketPrice.source.is_(None), MarketPrice.source != "sika_live")))
    ref_db = (db.scalar(select(MarketPrice.close).where(MarketPrice.instrument_id == inst_id, MarketPrice.session_date == last))
              if last else None)
    db.commit()   # libère la connexion AVANT le téléchargement : une connexion laissée ouverte pendant les appels HTTP est coupée par Supabase
    start = (last - timedelta(days=LOOKBACK_DAYS)) if last else date(1998, 9, 16)
    df = get_full_history(session, sika_t, start.isoformat(), today.isoformat())
    if df is None or df.empty:
        bilan["sans_donnees"].append(db_ticker)
        return
    df = df.assign(session_date=pd.to_datetime(df["date_parsed"]))
    if last:
        ref_row = df[df["session_date"].dt.date == last]
        if ref_db and len(ref_row) and abs(ref_row["Close"].iloc[0] / ref_db - 1) > REBASE_TOLERANCE:
            gap = abs(ref_row["Close"].iloc[0] / ref_db - 1)
            if gap > REBASE_MAX:
                log.warning("%s : base de prix modifiée chez Sika (%.2f en base, %.2f chez Sika le %s) -> "
                            "re-télécharger l'historique complet", db_ticker, ref_db, ref_row["Close"].iloc[0], last)
                bilan["a_rebaser"].append(db_ticker)
                return
            factor = ref_db / ref_row["Close"].iloc[0]
            log.info("%s : nouveaux cours recalés sur la base en place (facteur %.4f, écart %.1f %% le %s)",
                     db_ticker, factor, 100 * gap, last)
            df = df.assign(**{c: df[c] * factor for c in ("Open", "High", "Low", "Close")})
            bilan.setdefault("recales", []).append(db_ticker)
            ref_row = df[df["session_date"].dt.date == last]
        has_ref = len(ref_row) > 0
        frame = df[df["session_date"].dt.date >= last] if has_ref else df[df["session_date"].dt.date > last]
    else:
        has_ref, frame = False, df
    new = frame[frame["session_date"].dt.date > last] if last else frame
    if new.empty:
        return
    bilan["titres"] += 1
    bilan["ajoutes"] += len(new)
    if dry_run:
        return
    clean, _ = clean_prices(frame.assign(ticker=db_ticker)[["ticker", "session_date", "Open", "High", "Low",
                                                              "Close", "Volume"]])
    upsert_prices(db, clean, "sika_api", reference_rows=1 if (last and has_ref) else 0)


TENTATIVES = 3


def collect_prices(db: Session, session, today: date | None = None, tickers: list[str] | None = None,
                   dry_run: bool = False, pause: float = 5.0) -> dict:
    """Ajoute les séances postérieures à la dernière date en base. Retourne un bilan.

    Tolérant aux coupures de base (Supabase ferme les connexions inactives, mise en veille du PC...) : chaque titre est
    traité et validé séparément, repris jusqu'à TENTATIVES fois en cas de coupure ; un titre qui échoue est signalé dans
    bilan["echecs"] et n'empêche pas les autres. Relancer la collecte reprend où elle s'est arrêtée (elle est incrémentale).
    """
    today = today or date.today()
    stmt = select(Instrument.id, Instrument.ticker).order_by(Instrument.ticker)
    bilan = {"ajoutes": 0, "titres": 0, "a_rebaser": [], "inconnus": [], "sans_donnees": [], "echecs": []}
    cibles = [(i, t) for i, t in db.execute(stmt).all() if not tickers or t in {x.upper() for x in tickers}]
    db.commit()
    for inst_id, db_ticker in cibles:
        for essai in range(1, TENTATIVES + 1):
            avant = copy.deepcopy(bilan)
            try:
                _un_titre(db, session, inst_id, db_ticker, today, dry_run, bilan)
                break
            except (OperationalError, DBAPIError) as err:
                db.rollback()
                bilan.clear()
                bilan.update(avant)
                log.warning("%s : connexion à la base coupée (essai %d/%d) : %s", db_ticker, essai, TENTATIVES, str(err).splitlines()[0][:120])
                if essai == TENTATIVES:
                    bilan["echecs"].append(db_ticker)
                else:
                    time.sleep(pause * essai)
    return bilan
