"""Obligations cotées à la BRVM : cours du jour et rendement courant, pour comparer les emprunts entre eux.

Rendement courant = coupon annuel / cours. Le coupon annuel est LU (dernier coupon versé × nombre de coupons par an, d'après la périodicité
publiée), jamais déduit d'un nominal supposé : une donnée absente donne un rendement absent, pas un rendement deviné.
"""
from __future__ import annotations

from datetime import date
from statistics import median

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Bond, BondPayment, BondQuote

router = APIRouter(tags=["Obligations"])
PERIODES = {"annuel": 1, "semestriel": 2, "trimestriel": 4}
RENDEMENT_MIN, RENDEMENT_MAX = 0.5, 25.0     # hors de cette plage, le rendement calculé est jugé non fiable et n'est pas affiché
CATEGORIES = {"etat": "États", "prive": "Privées", "regional": "Régionales"}


def rendement_courant(cours: float | None, dernier_coupon: float | None, periodicite: str | None) -> tuple[float | None, str | None]:
    """(rendement % ou None, raison si None). Coupon annuel = dernier coupon versé × coupons par an."""
    m = PERIODES.get((periodicite or "").lower())
    if not cours or cours <= 0:
        return None, "pas de cours"
    if not dernier_coupon or dernier_coupon <= 0:
        return None, "dernier coupon inconnu"
    if m is None:
        return None, "périodicité inconnue"
    r = 100 * dernier_coupon * m / cours
    if not RENDEMENT_MIN <= r <= RENDEMENT_MAX:
        return None, f"rendement incohérent ({r:.1f} %)"
    return round(r, 2), None


@router.get("/obligations")
def obligations(db: Session = Depends(get_db)):
    """Une ligne par emprunt avec son dernier cours, puis un résumé par catégorie. Triées par rendement courant décroissant."""
    try:
        last = db.scalar(select(func.max(BondQuote.quote_date)))
        bonds = list(db.scalars(select(Bond)))
    except SQLAlchemyError:
        db.rollback()
        return {"date": None, "items": [], "resume": {}, "note": "Tables d'obligations absentes : python -m scripts.init_db puis python -m scripts.collect_bonds."}
    if last is None or not bonds:
        return {"date": None, "items": [], "resume": {}, "note": "Aucune cotation d'obligation en base : lancez python -m scripts.collect_bonds."}
    quotes = {q.bond_id: q for q in db.scalars(select(BondQuote).where(BondQuote.quote_date == last))}
    periodes: dict[int, str] = {}
    for p in db.scalars(select(BondPayment).where(BondPayment.bond_id.is_not(None), BondPayment.periodicity.is_not(None))
                        .order_by(BondPayment.payment_date)):
        periodes[p.bond_id] = p.periodicity          # l'avis le plus récent l'emporte
    annee = date.today().year
    items = []
    for b in bonds:
        q = quotes.get(b.id)
        if q is None:
            continue
        per = b.periodicity or periodes.get(b.id)
        rend, raison = rendement_courant(q.price_value, q.last_coupon_amount, per)
        echue = b.maturity_year is not None and b.maturity_year < annee
        items.append({
            "code": b.code, "nom": b.name, "emetteur": b.issuer, "categorie": b.category, "taux_nominal": b.coupon_rate,
            "emission": b.issue_year, "echeance": b.maturity_year, "annees_restantes": None if b.maturity_year is None else max(b.maturity_year - annee, 0),
            "echue": echue, "periodicite": per, "cours": q.price_value, "coupon_couru": q.accrued_coupon,
            "dernier_coupon_date": q.last_coupon_date.isoformat() if q.last_coupon_date else None, "dernier_coupon": q.last_coupon_amount,
            "rendement_courant": None if echue else rend, "raison_sans_rendement": "échue" if echue else raison})
    items.sort(key=lambda x: (x["rendement_courant"] is None, -(x["rendement_courant"] or 0), x["code"]))
    resume: dict[str, dict] = {}
    for cat in (None, *CATEGORIES):
        sel = [x for x in items if (cat is None or x["categorie"] == cat) and x["rendement_courant"] is not None]
        tous = [x for x in items if (cat is None or x["categorie"] == cat) and not x["echue"]]
        resume[cat or "tous"] = {"nb": len(tous), "nb_avec_rendement": len(sel),
                                 "mediane": round(median(x["rendement_courant"] for x in sel), 2) if sel else None,
                                 "meilleur": {"code": sel[0]["code"], "nom": sel[0]["nom"], "rendement": sel[0]["rendement_courant"]} if sel else None}
    return {"date": last.isoformat(), "items": items, "resume": resume,
            "note": "Rendement courant = coupon annuel / cours (hors coupon couru). Le coupon annuel est le dernier coupon versé × nombre de coupons par an. "
                    "Ce n'est pas un rendement à l'échéance : il ignore la prime ou la décote par rapport au nominal et l'amortissement éventuel. "
                    "Les emprunts sans cours, sans coupon lisible ou sans périodicité connue n'ont pas de rendement affiché."}
