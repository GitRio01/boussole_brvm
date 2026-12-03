"""Cotations en cours de séance : lecture du tableau « BRVM : les actions cotées » de Sika Finance (/marches/aaz).

Une seule page donne tous les titres (ouverture, haut, bas, volume, dernier cours, variation). On n'enregistre une
ligne `cours_intraday` que si le dernier cours ou le volume a changé depuis la ligne précédente du titre ; à la clôture,
le dernier instantané est écrit comme cours de la séance dans `cours_marche` (la collecte du soir le confirmera).
Si la page change de structure, `parse_quotes` renvoie une liste vide (jamais d'exception).
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime

import pandas as pd
from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Instrument, IntradayQuote, MarketPrice
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices

log = logging.getLogger(__name__)
URL_QUOTES = "https://www.sikafinance.com/marches/aaz"
_HREF = re.compile(r"cotation_([A-Za-z0-9\-]+)\.([a-z]{2})\b")


def _num(text: str | None) -> float | None:
    if text is None:
        return None
    t = text.replace(" ", "").replace(" ", "").replace(" ", "").replace("%", "").replace(",", ".").strip()
    try:
        return float(t)
    except ValueError:
        return None


def parse_quotes(html: str) -> list[dict]:
    """[{ticker, name, open, high, low, volume, last, variation}] pour chaque action du tableau `tblShare`."""
    table = BeautifulSoup(html, "html.parser").find("table", id="tblShare")
    if table is None:
        return []
    out = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 8:
            continue
        a = tds[0].find("a", href=True)
        m = _HREF.search(a["href"]) if a else None
        if not m:
            continue
        last = _num(tds[6].get_text())
        if last is None or last <= 0:
            continue
        vol = _num(tds[4].get_text())
        out.append(dict(ticker=f"{m.group(1)}.{m.group(2)}".upper(), name=" ".join(tds[0].get_text().split()),
                        open=_num(tds[1].get_text()), high=_num(tds[2].get_text()), low=_num(tds[3].get_text()),
                        volume=int(vol or 0), last=last, variation=_num(tds[7].get_text())))
    return out


# Anciens indices sectoriels : figés depuis le 31/12/2025 sur Sika, on ne les relit pas (une valeur figée ne doit pas passer pour du direct).
INDICES_FIGES = {"BRVMTR", "BRVMDI", "BRVMFI", "BRVMIN", "BRVMSP"}
_HREF_IDX = re.compile(r"cotation_([A-Za-z0-9\-]+)$")


def parse_indices(html: str) -> list[dict]:
    """[{ticker, name, open, high, low, volume, last, variation}] pour chaque indice du tableau `tabQuotes2` (même page).
    La variation affichée par Sika est parfois aberrante (ex. +239 % sur un indice sectoriel récent) : on la laisse vide,
    `save_snapshot` la recalcule depuis la dernière clôture en base."""
    table = BeautifulSoup(html, "html.parser").find("table", id="tabQuotes2")
    if table is None:
        return []
    out = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue
        a = tds[0].find("a", href=True)
        m = _HREF_IDX.search(a["href"]) if a else None
        if not m or m.group(1).upper() in INDICES_FIGES:
            continue
        last = _num(tds[4].get_text())
        if last is None or last <= 0:
            continue
        out.append(dict(ticker=m.group(1).upper(), name=" ".join(tds[0].get_text().split()), open=_num(tds[1].get_text()),
                        high=_num(tds[2].get_text()), low=_num(tds[3].get_text()), volume=0, last=last, variation=None, indice=True))
    return out


def parse_all(html: str) -> list[dict]:
    return parse_quotes(html) + parse_indices(html)


def derniere_seance(db: Session, jour: date) -> dict[int, tuple]:
    """{instrument_id: (close, open, high, low, volume)} de la dernière séance en base STRICTEMENT avant `jour`."""
    mx = (select(MarketPrice.instrument_id.label("i"), func.max(MarketPrice.session_date).label("d"))
          .where(MarketPrice.session_date < jour).group_by(MarketPrice.instrument_id).subquery())
    rows = db.execute(select(MarketPrice.instrument_id, MarketPrice.close, MarketPrice.open, MarketPrice.high, MarketPrice.low, MarketPrice.volume)
                      .join(mx, (mx.c.i == MarketPrice.instrument_id) & (mx.c.d == MarketPrice.session_date))).all()
    return {i: (c, o, h, lo, v) for i, c, o, h, lo, v in rows}


def est_perime(last, open_, high, low, volume, variation, veille: tuple | None) -> bool:
    """Vrai si l'instantané n'est que la séance PRÉCÉDENTE réaffichée : tant qu'un titre n'a pas coté, Sika garde les ouverture,
    haut, bas, volume et variation d'hier. Signes : dernier cours = clôture de la veille et (variation non nulle, impossible à
    ce prix, ou même volume ou mêmes ouverture/haut/bas que la veille). Un titre qui n'a pas coté n'a donc pas de cours du jour."""
    if veille is None or last is None or last != veille[0]:
        return False
    if variation not in (None, 0, 0.0):
        return True
    return (volume is not None and volume == veille[4]) or (open_, high, low) == tuple(veille[1:4])


def save_snapshot(db: Session, quotes: list[dict], now: datetime) -> int:
    """Écrit une ligne par titre dont le cours ou le volume a changé depuis la dernière ligne ; retourne le nombre de lignes."""
    ids = dict(db.execute(select(Instrument.ticker, Instrument.id).where(Instrument.instrument_type.in_(("action", "indice")))).all())
    debut = datetime.combine(now.date(), datetime.min.time())
    dernier = db.execute(select(IntradayQuote.instrument_id, func.max(IntradayQuote.quoted_at))
                         .where(IntradayQuote.quoted_at >= debut).group_by(IntradayQuote.instrument_id)).all()
    prev = {}
    for iid, ts in dernier:
        prev[iid] = db.execute(select(IntradayQuote.last, IntradayQuote.volume)
                               .where(IntradayQuote.instrument_id == iid, IntradayQuote.quoted_at == ts)).first()
    veilles = derniere_seance(db, now.date())
    n = 0
    for q in quotes:
        iid = ids.get(q["ticker"])
        if iid is None:
            continue
        if q.get("indice"):  # variation = dernière valeur / dernière clôture en base d'une séance antérieure
            ref = db.scalar(select(MarketPrice.close).where(MarketPrice.instrument_id == iid, MarketPrice.session_date < now.date())
                            .order_by(MarketPrice.session_date.desc()).limit(1))
            q = {**q, "variation": round((q["last"] / ref - 1) * 100, 2) if ref else None}
        if q.get("indice"):                       # un indice identique à la veille : pas de nouvelle valeur
            v = veilles.get(iid)
            if v is not None and q["last"] == v[0]:
                continue
        elif est_perime(q["last"], q["open"], q["high"], q["low"], q["volume"], q["variation"], veilles.get(iid)):
            continue                                # pas encore de cotation aujourd'hui : on n'enregistre pas la séance d'hier
        p = prev.get(iid)
        if p is not None and p[0] == q["last"] and p[1] == q["volume"]:
            continue
        db.add(IntradayQuote(instrument_id=iid, quoted_at=now, last=q["last"], open=q["open"], high=q["high"], low=q["low"],
                             volume=q["volume"], variation=q["variation"]))
        n += 1
    db.commit()
    return n


def close_session(db: Session, quotes: list[dict], day: date) -> int:
    """Écrit le dernier instantané comme séance du jour dans `cours_marche` (source « sika_live »). Appelée à chaque relevé qui change
    quelque chose : la séance du jour est écrasée par la dernière valeur jusqu'à la fermeture, puis confirmée par la collecte de 17 h."""
    rows = [dict(ticker=q["ticker"], session_date=pd.Timestamp(day), Open=q["open"] or q["last"], High=q["high"] or q["last"],
                 Low=q["low"] or q["last"], Close=q["last"], Volume=q["volume"]) for q in quotes]
    if not rows:
        return 0
    ids = dict(db.execute(select(Instrument.ticker, Instrument.id).where(Instrument.instrument_type.in_(("action", "indice")))).all())
    veilles = derniere_seance(db, day)
    par_ticker = {q["ticker"]: q for q in quotes}
    def stale(r):          # titre qui n'a pas coté ce jour : aucune séance n'est créée
        q, v = par_ticker[r["ticker"]], veilles.get(ids.get(r["ticker"]))
        return (q.get("indice") and v is not None and q["last"] == v[0]) or (not q.get("indice") and est_perime(
            q["last"], q["open"], q["high"], q["low"], q["volume"], q.get("variation"), v))
    rows = [r for r in rows if r["ticker"] in ids and not stale(r)]
    if not rows:
        return 0
    clean, _ = clean_prices(pd.DataFrame(rows))
    # variation : celle de Sika pour les actions (chiffre de la bourse, calculé sur son cours de référence), sinon clôture / clôture de la veille en base
    def variation(r):
        q = par_ticker[r["ticker"]]
        if not q.get("indice") and q.get("variation") is not None:
            return q["variation"]
        v = veilles.get(ids[r["ticker"]])
        return (r["Close"] / v[0] - 1) * 100 if v and v[0] else None
    variations = {r["ticker"]: variation(r) for r in rows}
    return upsert_prices(db, clean, "sika_live", reference_rows=0, variations=variations)

def reparer_variations(db: Session, depuis: date | None = None) -> int:
    """Renseigne la variation (%) des séances « sika_live » qui n'en ont pas : clôture / clôture de la séance précédente du titre.
    Sans elle, les tableaux affichent « — » dans la colonne Var. jour. Retourne le nombre de lignes corrigées."""
    q = select(MarketPrice).where(MarketPrice.source == "sika_live", MarketPrice.variation.is_(None))
    if depuis is not None:
        q = q.where(MarketPrice.session_date >= depuis)
    n = 0
    for r in db.scalars(q).all():
        prec = db.scalar(select(MarketPrice.close).where(MarketPrice.instrument_id == r.instrument_id, MarketPrice.session_date < r.session_date)
                         .order_by(MarketPrice.session_date.desc()).limit(1))
        if prec and r.close is not None:
            r.variation = float((r.close / prec - 1) * 100)
            n += 1
    db.commit()
    return n
