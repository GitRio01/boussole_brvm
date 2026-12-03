"""Charge les obligations BRVM en base : instruments, caractéristiques, cotations du jour, avis de paiement.

Idempotent : relancer ne duplique rien (instrument par ticker, cotation par (obligation, jour), avis par URL).
"""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors import bonds as bc
from app.models import Bond, BondPayment, BondQuote, Instrument

log = logging.getLogger(__name__)


def upsert_bonds(db: Session, rows: list[dict], today: date | None = None) -> dict:
    """Crée/met à jour instruments, bonds et la cotation du jour. Retourne des compteurs."""
    today = today or date.today()
    inst = {i.ticker: i for i in db.scalars(select(Instrument))}
    bonds = {b.code: b for b in db.scalars(select(Bond))}
    quotes = {(q.bond_id, q.quote_date): q for q in db.scalars(select(BondQuote).where(BondQuote.quote_date == today))}
    n = dict(instruments=0, bonds=0, quotes=0, ignores=0)
    for r in rows:
        code = r["code"]
        if not code:
            n["ignores"] += 1
            continue
        ins = inst.get(code)
        if ins is None:
            ins = Instrument(ticker=code, code=code, country=bc.country_from_code(code), instrument_type="obligation",
                             name=r["name"])
            db.add(ins)
            db.flush()
            inst[code] = ins
            n["instruments"] += 1
        elif ins.instrument_type != "obligation":
            log.warning("%s existe déjà comme %s : ignoré", code, ins.instrument_type)
            n["ignores"] += 1
            continue
        b = bonds.get(code)
        vals = dict(name=r["name"], issuer=bc.issuer_from_code(code), category=r.get("category") or (b.category if b else None),
                    coupon_rate=r["coupon_rate"], issue_year=r["issue_year"], maturity_year=r["maturity_year"],
                    issue_date_raw=r["issue_date_raw"])
        if b is None:
            b = Bond(instrument_id=ins.id, code=code, **vals)
            db.add(b)
            db.flush()
            bonds[code] = b
            n["bonds"] += 1
        else:
            for k, v in vals.items():
                setattr(b, k, v)
        q = quotes.get((b.id, today))
        qv = dict(price_value=r["price_value"], accrued_coupon=r["accrued_coupon"],
                  last_coupon_date=r["last_coupon_date"], last_coupon_amount=r["last_coupon_amount"])
        if q is None:
            db.add(BondQuote(bond_id=b.id, quote_date=today, **qv))
            n["quotes"] += 1
        else:
            for k, v in qv.items():
                setattr(q, k, v)
    db.commit()
    return n


def upsert_payments(db: Session, rows: list[dict]) -> dict:
    """Enregistre les avis de paiement (clé : URL du PDF) et rattache chacun à son obligation via le code du fichier."""
    bonds = {b.code: b for b in db.scalars(select(Bond))}
    known = {p.avis_url: p for p in db.scalars(select(BondPayment))}
    new = linked = 0
    for r in rows:
        b = bonds.get(r["code"] or "")
        if r["avis_url"] in known:
            p = known[r["avis_url"]]
            if p.bond_id is None and b is not None:
                p.bond_id = b.id
                linked += 1
            continue
        db.add(BondPayment(bond_id=b.id if b else None, code=r["code"], bond_name=r["bond_name"],
                           payment_date=r["payment_date"], ex_coupon_date=r["ex_coupon_date"],
                           pays_interest=r["pays_interest"], repays_capital=r["repays_capital"],
                           periodicity=r["periodicity"], avis_number=r["avis_number"], avis_url=r["avis_url"]))
        new += 1
        linked += 1 if b is not None else 0
    db.commit()
    return dict(nouveaux=new, rattaches=linked, total=len(rows))
