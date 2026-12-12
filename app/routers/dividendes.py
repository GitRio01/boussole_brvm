"""Dividendes par action et leur évolution dans le temps (aucune table nouvelle : lit `dividendes`, `dividendes_verses` et les fiches
chiffrées Sika à travers `dividend_map`, la même source que l'analyse fondamentale et la simulation)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Instrument, MarketPrice, PaidDividend
from app.nlp.names import full_name
from app.routers.fundamentals import dividend_dates, dividend_map
from app.routers.stocks import get_instrument_or_404

router = APIRouter(tags=["Dividendes"])
NOTE = ("Dividende par action en FCFA, net de retenue lorsque la source le précise, ramené à l'échelle des cours ajustés (fractionnements). "
        "L'exercice Y est généralement payé en Y+1. Le rendement compare le dernier dividende au dernier cours. Sources : Sika Finance et documents officiels de la BRVM.")


def _var(cur, prev):
    return None if cur is None or not prev or prev <= 0 else round((cur / prev - 1) * 100, 1)


def _serie(par_an: dict[int, float], dates: dict[int, object]) -> list[dict]:
    out, prev = [], None
    base = next((v for _, v in sorted(par_an.items()) if v and v > 0), None)
    for y in sorted(par_an):
        v = par_an[y]
        out.append({"annee": y, "dividende": v, "variation_pct": _var(v, prev), "indice_base_100": round(v / base * 100, 1) if base and v is not None else None,
                    "date_paiement": dates.get(y).isoformat() if dates.get(y) else None})
        prev = v
    return out


def _resume(par_an: dict[int, float], cours: float | None) -> dict | None:
    ans = sorted(y for y, v in par_an.items() if v is not None)
    if not ans:
        return None
    dernier = ans[-1]
    v = par_an[dernier]
    prec = next((par_an[y] for y in reversed(ans[:-1])), None)
    serie = 0                                   # exercices consécutifs payés, jusqu'au dernier connu
    for y in range(dernier, ans[0] - 1, -1):
        if par_an.get(y) and par_an[y] > 0:
            serie += 1
        else:
            break
    hausses = sum(1 for a, b in zip(ans, ans[1:]) if par_an[b] and par_an[a] and par_an[b] > par_an[a])
    premier = next((y for y in ans if par_an[y] and par_an[y] > 0), None)
    duree = dernier - premier if premier else 0
    cagr = round(((v / par_an[premier]) ** (1 / duree) - 1) * 100, 1) if premier and duree >= 3 and v and v > 0 else None
    return {"dernier_exercice": dernier, "dernier_dividende": v, "variation_pct": _var(v, prec), "premier_exercice": ans[0],
            "nb_exercices": len(ans), "serie_payee": serie, "hausses": hausses, "croissance_annuelle_pct": cagr,
            "rendement_pct": round(v / cours * 100, 2) if cours and v else None}


def _derniers_cours(db: Session) -> dict[str, float]:
    d = select(MarketPrice.instrument_id, func.max(MarketPrice.session_date).label("d")).group_by(MarketPrice.instrument_id).subquery()
    return {t: float(c) for t, c in db.execute(
        select(Instrument.ticker, MarketPrice.close).join(d, d.c.instrument_id == Instrument.id)
        .join(MarketPrice, (MarketPrice.instrument_id == Instrument.id) & (MarketPrice.session_date == d.c.d)))}


@router.get("/dividendes")
def liste(db: Session = Depends(get_db)):
    """Une ligne par action : dernier dividende, variation, série de versements, croissance annuelle moyenne, rendement."""
    dm, dd, cours = dividend_map(db), dividend_dates(db), _derniers_cours(db)
    titres = []
    for t, code, name in db.execute(select(Instrument.ticker, Instrument.code, Instrument.name)
                                    .where(Instrument.instrument_type == "action").order_by(Instrument.ticker)).all():
        r = _resume(dm.get(t, {}), cours.get(t))
        if r:
            dp = dd.get(t, {}).get(r["dernier_exercice"])
            titres.append({"ticker": t, "code": code, "nom": full_name(code, name), "date_paiement": dp.isoformat() if dp else None, **r})
    sans = [t for (t,) in db.execute(select(Instrument.ticker).where(Instrument.instrument_type == "action")).all() if t not in dm]
    return {"titres": titres, "sans_dividende": sorted(sans), "note": NOTE}


def _statut(ex: date | None, pay: date | None, today: date) -> str:
    if pay and pay <= today:
        return "Payé"
    if ex and ex <= today:
        return "Détaché, paiement à venir" if pay else "Détaché, paiement non communiqué"
    return "Annoncé"


@router.get("/dividendes/calendrier")
def calendrier(db: Session = Depends(get_db)):
    """Calendrier : un dividende par ligne avec sa date de détachement et de paiement (documents officiels de la BRVM, table `dividendes_verses`)."""
    today = date.today()
    noms = {t: (c, full_name(c, n)) for t, c, n in db.execute(select(Instrument.ticker, Instrument.code, Instrument.name)).all()}
    lignes, datees = [], set()
    for v in db.scalars(select(PaidDividend).where((PaidDividend.ex_date.is_not(None)) | (PaidDividend.pay_date.is_not(None)))):
        code, nom = noms.get(v.ticker, (v.ticker.split(".")[0], None))
        datees.add((v.ticker, v.year))
        lignes.append({"ticker": v.ticker, "code": code, "nom": nom, "exercice": v.year, "net": v.net_per_share, "brut": v.gross_per_share,
                       "detachement": v.ex_date.isoformat() if v.ex_date else None, "paiement": v.pay_date.isoformat() if v.pay_date else None,
                       "statut": _statut(v.ex_date, v.pay_date, today), "source": v.source, "doc_url": v.doc_url})
    sans_date = sum(1 for t, par_an in dividend_map(db).items() for y, m in par_an.items() if m and (t, y) not in datees)
    return {"date_du_jour": today.isoformat(), "lignes": lignes, "exercices_sans_date": sans_date, "note": NOTE}


@router.get("/dividendes/{ticker}")
def detail(ticker: str, db: Session = Depends(get_db)):
    """Dividende par exercice d'un titre : montant, variation sur l'exercice précédent, indice base 100 sur le premier exercice."""
    inst = get_instrument_or_404(db, ticker)
    par_an = dividend_map(db).get(inst.ticker, {})
    cours = _derniers_cours(db).get(inst.ticker)
    return {"ticker": inst.ticker, "nom": full_name(inst.code, inst.name), "cours": cours, "resume": _resume(par_an, cours),
            "annees": _serie(par_an, dividend_dates(db).get(inst.ticker, {})), "note": NOTE}
