"""Simulation d'investissement : ce que vaudrait un portefeuille, son passé rejoué et sa marge à 90 % sur l'horizon choisi.

Principe (identique aux scénarios de risque par titre) : aucune direction n'est annoncée. La valeur centrale est la valeur
actuelle du portefeuille ; la marge vient de la distribution historique des variations de CE portefeuille (les quantités
achetées rejouées sur les cours passés) sur le même nombre de séances, donc la diversification est prise en compte.
Frais : courtage de la SGI (+ taxe éventuelle) et commissions BRVM 0,2 % + DC/BR 0,1 %, à l'achat comme à la vente.
Dividendes non inclus ; ordres supposés exécutés au dernier cours.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, not_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.features.alternative import EXCLUS_DOCS
from app.ml.predict import RECENT_DAYS, WIDEN_AFTER_DOCUMENT
from app.ml.scenario import scenario_from_history, scenario_par_volatilite
from app.ml.plan import PLANS, dates_versements, evenements_dividendes, rejouer
from app.models import CorporateAction, Document, Instrument
from app.nlp.names import full_name
from app.nlp.sectors import sector_of
from app.pipeline.adjust import load_adjusted_history
from app.routers.fundamentals import dividend_dates, dividend_map
from app.schemas import SimCone, SimLine, SimPoint, SimulationOut

router = APIRouter(tags=["Simulation"])
EXCHANGE_FEES_PCT = 0.3      # commission BRVM 0,2 % + commission DC/BR 0,1 %
MAX_LINES = 15
GRID = (5, 10, 20, 40, 60, 90, 120, 180, 250, 500, 750, 1250, 1875, 2500)


def parse_positions(text: str) -> list[tuple[str, float]]:
    """« SNTS.SN:2000000,SGBC.CI:1000000 » -> [(ticker, montant FCFA)]. Un titre répété voit ses montants additionnés."""
    out: dict[str, float] = {}
    for part in (p.strip() for p in text.split(",") if p.strip()):
        t, _, a = part.partition(":")
        try:
            amount = float(a)
        except ValueError:
            raise HTTPException(422, f"Montant illisible pour « {part} » (format attendu : SNTS.SN:2000000).") from None
        if not t.strip() or not math.isfinite(amount) or amount <= 0:
            raise HTTPException(422, f"Ligne invalide : « {part} ».")
        out[t.strip().upper()] = out.get(t.strip().upper(), 0.0) + amount
    if not out:
        raise HTTPException(422, "Aucune ligne de portefeuille.")
    if len(out) > MAX_LINES:
        raise HTTPException(422, f"{MAX_LINES} lignes au maximum.")
    return list(out.items())


def fee_rate(sgi_rate_pct: float, tax_rate_pct: float) -> float:
    """Frais d'une opération, en fraction du montant : courtage (+ taxe sur le courtage) + commissions BRVM et DC/BR."""
    return (sgi_rate_pct * (1 + tax_rate_pct / 100) + EXCHANGE_FEES_PCT) / 100


def _scenario(series: pd.DataFrame, horizon: int, widen: float) -> dict:
    """Mesure directe sur l'historique ; à défaut (historique trop court pour cet horizon), repli par la volatilité."""
    try:
        return scenario_from_history(series, horizon, widen=widen)
    except ValueError:
        return scenario_par_volatilite(series, horizon, widen=widen)


def _downsample(s: pd.Series, n: int = 360) -> pd.Series:
    if len(s) <= n:
        return s
    idx = np.unique(np.append(np.linspace(0, len(s) - 1, n).astype(int), len(s) - 1))
    return s.iloc[idx]


@router.get("/simulation", response_model=SimulationOut)
def simulation(positions: str = Query(..., description="Lignes « TICKER:montant FCFA » séparées par des virgules"),
               horizon: int = Query(60, ge=5, le=2500, description="séances à venir"),
               sgi_rate: float = Query(1.0, ge=0, le=5, description="courtage de la SGI, % du montant"),
               tax_rate: float = Query(0.0, ge=0, le=30, description="taxe sur le courtage, %"),
               history_years: int = Query(3, ge=1, le=20),
               history_from: date | None = Query(None, description="début de l'historique affiché (AAAA-MM-JJ), remplace history_years"),
               db: Session = Depends(get_db)):
    lines_in = parse_positions(positions)
    f = fee_rate(sgi_rate, tax_rate)
    insts = {i.ticker: i for i in db.scalars(select(Instrument).where(Instrument.ticker.in_([t for t, _ in lines_in])))}
    unknown = [t for t, _ in lines_in if t not in insts]
    if unknown:
        raise HTTPException(404, f"Titre inconnu : {', '.join(unknown)}")
    bad = [t for t, _ in lines_in if insts[t].instrument_type != "action"]
    if bad:
        raise HTTPException(422, f"Seules les actions peuvent être simulées ({', '.join(bad)} n'en est pas une).")

    frames, shares, lines, warnings = {}, {}, [], []
    for t, amount in lines_in:
        h = load_adjusted_history(db, t)
        h = h[h["close"] > 0].reset_index(drop=True)
        if len(h) < 80:
            raise HTTPException(422, f"Historique trop court pour {t} ({len(h)} séances).")
        price = float(h["close"].iloc[-1])
        n = math.floor(amount / (price * (1 + f)))
        if n < 1:
            raise HTTPException(422, f"Montant trop faible pour acheter un titre {t} (cours {price:,.0f} FCFA, frais compris).".replace(",", " "))
        frames[t], shares[t] = h, n
        lines.append((t, amount, price, n))

    # Valeur du portefeuille actuel rejoué sur les cours passés (période commune à tous les titres).
    wide = pd.concat({t: h.assign(session_date=pd.to_datetime(h["session_date"])).set_index("session_date")["close"] for t, h in frames.items()}, axis=1)
    wide = wide.sort_index()
    wide = wide.loc[max(wide[c].first_valid_index() for c in wide.columns):].ffill()
    value = (wide * pd.Series(shares)).sum(axis=1)
    value = value[value > 0]
    years_avail = float((value.index[-1] - value.index[0]).days / 365.25)
    if len(value) < 80:
        raise HTTPException(422, f"Historique commun trop court ({len(value)} séances communes, minimum 80). Retirer un titre récemment coté.")
    if years_avail < history_years:
        warnings.append(f"Historique commun disponible : {years_avail:.1f} an(s) seulement (le titre le plus récent limite la période).")

    if len(value) < horizon + 100:   # pas assez d'historique pour mesurer directement : repli par la volatilité (annoncé plus bas)
        pass
    elif horizon > 250 and len(value) / horizon < 6:
        nb = int(len(value) / horizon)
        ans = horizon / 250
        warnings.append(f"Estimation peu précise. Vous demandez où pourrait être votre portefeuille dans {ans:.0f} an(s) ; pour cela, on regarde ce qui s'est passé "
                        f"par le passé sur {ans:.0f} an(s). Or en {years_avail:.0f} ans d'historique, il n'y a que {nb} périodes de {ans:.0f} ans bien distinctes : "
                        f"c'est peu pour en tirer une fourchette fiable (la fourchette affichée est donc très large et incertaine). "
                        f"Sur 1 an, il y en a {years_avail:.0f} : l'estimation est beaucoup plus solide.")
    last_day = value.index[-1]
    since = last_day.to_pydatetime() - timedelta(days=RECENT_DAYS)
    n_docs = db.scalar(select(func.count()).select_from(Document).where(
        Document.ticker.in_(list(frames)), Document.published_at >= since,
        *[not_(Document.doc_type.startswith(p)) for p in EXCLUS_DOCS])) or 0
    widen = WIDEN_AFTER_DOCUMENT if n_docs else 1.0
    if n_docs:
        warnings.append(f"Marge élargie de 20 % : {n_docs} publication(s) récente(s) d'une société du portefeuille.")

    series = pd.DataFrame({"session_date": value.index, "close": value.to_numpy()})
    now = float(value.iloc[-1])
    cone, main = [], None
    for h in sorted({g for g in GRID if g < horizon} | {horizon}):
        try:
            r = _scenario(series, h, widen)
        except ValueError:
            if h == horizon:
                raise HTTPException(422, "Historique insuffisant pour estimer la marge à cet horizon.") from None
            continue
        cone.append(SimCone(horizon=h, date=r["target_date"], lower=r["lower_90"], center=now, upper=r["upper_90"]))
        if h == horizon:
            main = r
    estimation = "volatilité" if main.get("par_volatilite") else "historique"
    if estimation == "volatilité":
        warnings.append(f"L'historique commun ({years_avail:.1f} an(s)) est trop court pour mesurer directement ce qui s'est passé sur {horizon / 250:.1f} an(s). "
                        "La fourchette est donc estimée à partir de l'agitation quotidienne du portefeuille, étendue à la durée demandée : "
                        "c'est plus approximatif qu'une mesure directe, et aucun test de fiabilité n'est possible.")

    debut_aff = pd.Timestamp(history_from) if history_from else last_day - pd.Timedelta(days=int(365.25 * history_years))
    win = value[value.index >= debut_aff]
    if len(win) < 2:
        win = value.iloc[-2:]
    peak = win.cummax()
    rets = np.diff(np.log(value.to_numpy()[-251:]))
    per_line, wl, wu = [], 0.0, 0.0
    invested = sum(shares[t] * p for t, _, p, _ in lines)
    for t, amount, price, n in lines:
        try:
            r = _scenario(frames[t].assign(close=frames[t]["close"]), horizon, widen)
            lo, up = (r["lower_90"] / price - 1) * 100, (r["upper_90"] / price - 1) * 100
        except ValueError:
            lo = up = None
        v = n * price
        w = v / invested
        if lo is not None:
            wl, wu = wl + w * lo, wu + w * up
        inst = insts[t]
        per_line.append(SimLine(ticker=t, name=full_name(inst.code, inst.name), sector=sector_of(inst.code), price=price, shares=n,
                                value=v, weight=w * 100, fees_buy=v * f, lower_pct=lo, upper_pct=up))
    fees_buy = invested * f
    return SimulationOut(
        as_of=last_day.date(), horizon=horizon, budget=sum(a for _, a in lines_in), invested=invested, fees_buy=fees_buy,
        cash_left=sum(a for _, a in lines_in) - invested - fees_buy, value_now=now, net_if_sold=now * (1 - f),
        breakeven_pct=((1 + f) / (1 - f) - 1) * 100, fee_rate_pct=f * 100, history_years_available=years_avail,
        annual_vol=float(np.std(rets, ddof=1) * math.sqrt(250) * 100) if len(rets) > 30 else None,
        max_drawdown=float(((win / peak) - 1).min() * 100) if len(win) > 1 else None,
        perf_window=float(win.iloc[-1] / win.iloc[0] - 1) * 100 if len(win) > 1 else None,
        interval_widened=bool(n_docs), estimation=estimation, coverage=main["interval_coverage"], n_samples=main["n_samples"],
        lower=main["lower_90"], upper=main["upper_90"], lines=per_line,
        history=[SimPoint(date=d.date(), value=float(v)) for d, v in _downsample(win).items()], cone=cone,
        line_lower_pct=wl if per_line else None, line_upper_pct=wu if per_line else None, warnings=warnings)


@router.get("/simulation/rejeu")
def rejeu(positions: str = Query(..., description="Lignes « TICKER:montant FCFA » : en mode « unique » le total est le budget ; en mode mensuel/annuel le total est le MONTANT DE CHAQUE VERSEMENT. Les montants donnent les poids"),
          plan: str = Query("unique", description="unique | mensuel | annuel (versements égaux sur la durée)"),
          reinvestir: bool = Query(False, description="réinvestir les dividendes en titres du même émetteur"),
          annees: int = Query(5, ge=1, le=20, description="durée rejouée, en années (ignorée si `debut` est donné)"),
          debut: date | None = Query(None, description="date de début choisie (AAAA-MM-JJ) : remplace `annees`"),
          fin: date | None = Query(None, description="date de fin choisie (AAAA-MM-JJ), par défaut le dernier cours"),
          retenue: float = Query(0.0, ge=0, le=40, description="retenue SUPPLÉMENTAIRE, % : les montants de la base sont déjà nets de la retenue à la source (laisser 0)"),
          mois_paiement: int = Query(6, ge=1, le=12, description="mois présumé du paiement du dividende (année suivant l'exercice)"),
          sgi_rate: float = Query(1.0, ge=0, le=5), tax_rate: float = Query(0.0, ge=0, le=30),
          db: Session = Depends(get_db)):
    """Ce qu'aurait donné ce portefeuille dans le passé selon le mode d'investissement, avec ou sans réinvestissement des dividendes.
    Renvoie le scénario choisi (avec sa courbe) et la comparaison des six combinaisons (3 modes x réinvesti ou non)."""
    if plan not in PLANS:
        raise HTTPException(422, f"plan : {', '.join(PLANS)}.")
    lines_in = parse_positions(positions)
    f = fee_rate(sgi_rate, tax_rate)
    insts = {i.ticker: i for i in db.scalars(select(Instrument).where(Instrument.ticker.in_([t for t, _ in lines_in])))}
    unknown = [t for t, _ in lines_in if t not in insts]
    if unknown:
        raise HTTPException(404, f"Titre inconnu : {', '.join(unknown)}")
    bad = [t for t, _ in lines_in if insts[t].instrument_type != "action"]
    if bad:
        raise HTTPException(422, f"Seules les actions peuvent être simulées ({', '.join(bad)} n'en est pas une).")
    saisi = sum(a for _, a in lines_in)
    poids = {t: a / saisi for t, a in lines_in}
    series = {}
    for t, _ in lines_in:
        h = load_adjusted_history(db, t)
        h = h[h["close"] > 0]
        if len(h) < 60:
            raise HTTPException(422, f"Historique trop court pour {t} ({len(h)} séances).")
        series[t] = h.assign(session_date=pd.to_datetime(h["session_date"])).set_index("session_date")["close"]
    wide = pd.concat(series, axis=1).sort_index()
    wide = wide.loc[max(wide[c].first_valid_index() for c in wide.columns):].ffill()
    warnings = []
    if fin is not None:
        wide = wide.loc[:pd.Timestamp(fin)]
    if debut is not None:
        if fin is not None and debut >= fin:
            raise HTTPException(422, "La date de début doit précéder la date de fin.")
        if pd.Timestamp(debut) < wide.index[0]:
            warnings.append(f"L'historique commun de ces titres ne commence que le {wide.index[0].date()} : le rejeu part de cette date, pas du {debut}.")
        wide = wide.loc[pd.Timestamp(debut):]
        annees = 20          # la période est bornée par les dates choisies (cours découpés), pas par une durée
    if len(wide) < 20:
        raise HTTPException(422, "Moins de 20 séances dans la période choisie : élargissez les dates.")
    # Le total saisi est le budget en mode « unique », et le montant de CHAQUE versement en mode mensuel/annuel.
    debut_v = max(wide.index[-1] - pd.DateOffset(years=annees), wide.index[0])
    nb_choisi = len(dates_versements(wide.index, debut_v, annees, plan)) or 1
    budget = saisi * nb_choisi if plan != "unique" else saisi
    dispo = float((wide.index[-1] - wide.index[0]).days / 365.25)
    if debut is None and dispo < annees:
        warnings.append(f"Historique commun de {dispo:.1f} an(s) seulement : le rejeu porte sur cette durée, pas sur {annees} ans (le titre le plus récent limite la période).")
    # Dividendes : montants par exercice (Sika) ramenés aux « unités actuelles » des cours ajustés (fractionnements postérieurs au paiement).
    dm = dividend_map(db)
    dates_pay = dividend_dates(db)
    debut_rejeu = max(wide.index[0], wide.index[-1] - pd.DateOffset(years=annees))
    divs: dict[str, dict[int, float]] = {}
    tardifs: list[tuple[str, int, pd.Timestamp]] = []
    for t, _ in lines_in:
        acts = [(a.action_date, a.ratio) for a in db.scalars(select(CorporateAction).where(
            CorporateAction.instrument_id == insts[t].id, CorporateAction.kind == "split")) if a.ratio and a.ratio > 0]
        out = {}
        for annee, montant in dm.get(t, {}).items():
            pay = pd.Timestamp(year=annee + 1, month=mois_paiement, day=28)
            ratio = float(np.prod([r for d, r in acts if pd.Timestamp(d) > pay] or [1.0]))
            out[annee] = montant / ratio
        if not out:
            warnings.append(f"Aucun dividende connu pour {t} : il est traité comme sans dividende.")
        else:
            premier = min(out)
            # Le dividende de l'exercice (premier - 1) serait payé en `premier` : il manque, et il compte seulement s'il tombe dans le rejeu.
            manquant = pd.Timestamp(year=premier, month=mois_paiement, day=28)
            if manquant >= debut_rejeu:
                tardifs.append((t, premier, manquant))
            trous = sorted(set(range(premier, max(out) + 1)) - set(out))
            if trous:
                warnings.append(f"Dividendes de {t} : exercice(s) {', '.join(map(str, trous))} absent(s) de la base, comptés comme sans dividende.")
        divs[t] = out
    if tardifs:   # un seul message pour tous les titres dont les dividendes connus commencent après le début du rejeu
        liste = ", ".join(f"{t} (depuis l'exercice {e})" for t, e, _ in tardifs)
        complet = int((wide.index[-1] - max(d for _, _, d in tardifs)).days // 365.25)
        conseil = (f" Pour un rejeu avec tous les dividendes connus, choisissez une durée d'au plus {complet} an{'s' if complet > 1 else ''}." if complet >= 1 else "")
        warnings.append(f"Dividendes connus seulement à partir d'une date récente pour : {liste}. Avant, aucun dividende n'est compté : "
                        f"le résultat est SOUS-ESTIMÉ sur cette part de la période.{conseil}")
    grille = []
    for p_ in PLANS:
        for rei in (False, True):
            r = rejouer(wide, poids, budget, p_, annees, f, divs, reinvestir=rei, retenue_pct=retenue, mois_paiement=mois_paiement,
                       dates_paiement=dates_pay)
            grille.append(r)
    choisi = next(r for r in grille if r["plan"] == plan and r["reinvestir"] == reinvestir)
    for e in choisi["ecartes"]:
        warnings.append(f"Dividende {e['exercice']} de {e['ticker']} écarté : {e['montant']:.0f} FCFA = {e['rendement_pct']:.0f} % du cours ajusté "
                        "(probable opération sur titres non répercutée dans le montant).")
    comparaison = [{k: v for k, v in r.items() if k not in ("courbe", "ecartes", "titres")} for r in grille]
    return {
        "choisi": choisi, "comparaison": comparaison, "budget": budget, "saisi": saisi, "versement_saisi": saisi if plan != "unique" else None, "poids": poids, "frais_pct": f * 100, "annees_rejouees": choisi["debut"],
        "retenue_pct": retenue, "mois_paiement": mois_paiement, "warnings": warnings,
        "hypotheses": ["Cours ajustés des fractionnements ; ordres exécutés au cours de clôture, titres entiers, frais d'achat à chaque versement et frais de vente à la sortie.",
                       f"Dividende de l'exercice Y supposé payé en {mois_paiement:02d}/Y+1 (la base ne contient pas les dates de détachement) ; date réelle de paiement quand elle est connue (calendriers BRVM).",
                       "Les dividendes de la base sont des montants NETS de la retenue à la source (IRVM) ; la retenue saisie s'ajoute, elle ne la remplace pas.",
                       "Dividendes non réinvestis : conservés en espèces sans intérêt. Sommes non investies (arrondis) conservées en espèces.",
                       "On suppose que les cours de la base ne contiennent pas déjà les dividendes (cours ajustés des opérations sur titres seulement)."],
    }
