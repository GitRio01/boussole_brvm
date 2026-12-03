"""Analyse fondamentale : chiffres publiés (Sika Finance) + ratios recalculés avec le cours de la base."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import BalanceSheet, CorporateAction, Dividend, FinancialStatement, Instrument, MarketPrice, PaidDividend
from app.nlp import companies
from app.routers.stocks import get_instrument_or_404
from app.schemas import BalanceYear, FundamentalsOut, FundamentalSummary, FundamentalYear

router = APIRouter(tags=["Fondamentaux"])


def _ratio(num, den, scale=100.0):
    return None if num is None or not den else num / den * scale


def _growth(cur, prev):
    return None if cur is None or not prev or prev <= 0 else (cur / prev - 1) * 100


def _cagr(first, last, years):
    return None if not first or not last or first <= 0 or last <= 0 or years < 1 else ((last / first) ** (1 / years) - 1) * 100


def dividend_map(db: Session, code_to_ticker: dict[str, str] | None = None, avec_documents: bool = True) -> dict[str, dict[int, float]]:
    """{ticker: {exercice: dividende par action}} d'après le tableau de dividendes de Sika (table `dividendes`).
    Un dividende sans ticker est rattaché par le nom de la société (souvent tronqué par Sika)."""
    out: dict[str, dict[int, float]] = {}
    try:
        rows = db.scalars(select(Dividend)).all()
    except SQLAlchemyError:
        db.rollback()
        return out
    if code_to_ticker is None:
        code_to_ticker = {c: t for c, t in db.execute(select(Instrument.code, Instrument.ticker)).all()}
    for d in rows:
        if d.amount is None:
            continue
        t = d.ticker or code_to_ticker.get(companies.company_to_code(d.company) or "")
        if t:
            out.setdefault(t, {})[d.year] = d.amount
    try:  # exercices que Sika n'a pas : montants nets lus dans les documents officiels (dividendes_verses)
        # (avec_documents=False : référence Sika seule, l'extracteur ne doit pas se comparer à ses propres écritures)
        for v in (db.scalars(select(PaidDividend)) if avec_documents else []):
            deja = out.setdefault(v.ticker, {}).get(v.year)
            # Sika donne parfois le BRUT (égal au brut des documents à 1,6 % près) : le net des documents est alors le bon chiffre
            sika_brut = (deja is not None and v.gross_per_share and abs(deja - v.gross_per_share) / v.gross_per_share < 0.016
                         and v.net_per_share < deja * 0.97 and v.source in ("esv", "calendrier"))
            if deja is None or sika_brut:
                out[v.ticker][v.year] = v.net_per_share
    except SQLAlchemyError:
        db.rollback()
    try:  # dividende par action des fiches chiffrées Sika (même échelle, net) en dernier recours (certaines fiches donnent le brut : les documents vérifiés passent avant)
        for f in db.scalars(select(FinancialStatement).where(FinancialStatement.dividend_ps.is_not(None))):
            if f.dividend_ps > 0:
                out.setdefault(f.ticker, {}).setdefault(f.year, f.dividend_ps)
    except SQLAlchemyError:
        db.rollback()
    return out


def dividend_dates(db: Session) -> dict[str, dict[int, date]]:
    """{ticker: {exercice: date de paiement}} pour les dividendes dont la date réelle est connue."""
    out: dict[str, dict[int, date]] = {}
    try:
        for v in db.scalars(select(PaidDividend).where(PaidDividend.pay_date.is_not(None))):
            out.setdefault(v.ticker, {})[v.year] = v.pay_date
    except SQLAlchemyError:
        db.rollback()
    return out


def build_years(rows: list[FinancialStatement], divs: dict[int, float] | None = None) -> list[FundamentalYear]:
    """`divs` : dividendes par exercice venant du tableau de dividendes, utilisés quand la fiche chiffrée n'en donne pas."""
    out, prev, divs = [], None, divs or {}
    for r in sorted(rows, key=lambda r: r.year):
        dps = r.dividend_ps if r.dividend_ps is not None else divs.get(r.year)
        out.append(FundamentalYear(
            year=r.year, revenue=r.revenue, net_income=r.net_income, eps=r.eps, dividend_ps=dps,
            revenue_growth=_growth(r.revenue, prev.revenue) if prev and prev.year == r.year - 1 else None,
            net_income_growth=_growth(r.net_income, prev.net_income) if prev and prev.year == r.year - 1 else None,
            net_margin=_ratio(r.net_income, r.revenue), payout=_ratio(dps, r.eps)))
        prev = r
    return out


def extend_years(years: list[FundamentalYear], bal_rows: list[BalanceSheet], divs: dict[int, float] | None) -> list[FundamentalYear]:
    """Ajoute les exercices que Sika n'a pas : résultat net lu dans les bilans PDF (jusqu'en 2002) et dividendes des documents
    officiels (2015+). Chiffre d'affaires, BNPA, marge et payout restent absents (None) : rien n'est estimé."""
    have = {y.year for y in years}
    ni = {b.year: b.net_income for b in bal_rows if b.net_income is not None}
    divs = divs or {}
    new = {}
    for yr in set(ni) | set(divs):
        if yr in have:
            continue
        src = " + ".join(x for x, ok in (("bilan PDF", yr in ni), ("dividende documents", yr in divs)) if ok)
        new[yr] = FundamentalYear(year=yr, revenue=None, net_income=ni.get(yr), eps=None, dividend_ps=divs.get(yr),
                                  revenue_growth=None, net_income_growth=None, net_margin=None, payout=None, source=src)
    for y in years:
        y.source = y.source or "Sika Finance"
    allr = sorted(list(years) + list(new.values()), key=lambda y: y.year)
    by = {y.year: y for y in allr}
    for y in allr:
        p = by.get(y.year - 1)
        if y.net_income_growth is None and p is not None:
            y.net_income_growth = _growth(y.net_income, p.net_income)
    return allr


def estimate_eps(years: list[FundamentalYear], bal_rows: list[BalanceSheet], has_split: bool = False) -> int:
    """BNPA ESTIMÉ des exercices antérieurs à Sika : résultat net du bilan PDF ÷ nombre d'actions déduit des exercices Sika
    (résultat net / BNPA). N'est fait que si ce nombre d'actions est stable (±3 % sur au moins 2 exercices), si aucun fractionnement
    n'est enregistré et si le résultat net des PDF concorde (±10 %) avec celui de Sika sur les exercices communs. Les points sont marqués
    `eps_estimated` ; le payout n'est pas recalculé. Retourne le nombre d'exercices estimés."""
    if has_split:
        return 0
    sika = [y for y in years if y.eps and y.net_income and y.eps > 0 and y.net_income > 0 and not y.eps_estimated]
    if len(sika) < 2:
        return 0
    sh = sorted(y.net_income * 1e6 / y.eps for y in sika)
    med = sh[len(sh) // 2]
    if any(abs(x / med - 1) > 0.03 for x in sh):
        return 0
    pdf = {b.year: b.net_income for b in bal_rows if b.net_income is not None}
    commun = [(pdf[y.year], y.net_income) for y in sika if y.year in pdf]
    if not commun or any(abs(a / b - 1) > 0.10 for a, b in commun):
        return 0
    first = min(y.year for y in sika)
    n = 0
    for y in years:
        if y.year < first and y.eps is None and y.net_income is not None:
            y.eps, y.eps_estimated, n = y.net_income * 1e6 / med, True, n + 1
    return n


def _span(years: list[FundamentalYear], attr: str):
    """(première, dernière, écart d'années) sur les exercices où la valeur existe."""
    pts = [(y.year, getattr(y, attr)) for y in years if getattr(y, attr) is not None]
    return (None, None, 0) if len(pts) < 2 else (pts[0][1], pts[-1][1], pts[-1][0] - pts[0][0])


def build_balance(rows: list[BalanceSheet], sika_ni: dict[int, float]) -> list[BalanceYear]:
    """Ratios de bilan par exercice. ROE sur capitaux propres moyens quand l'exercice précédent est connu ; un résultat
    net lu dans le PDF l'emporte sur celui de Sika (même état que le bilan). Capitaux propres <= 0 : ROE non calculé."""
    by_year = {b.year: b for b in rows}
    out = []
    for b in sorted(rows, key=lambda b: b.year):
        prev = by_year.get(b.year - 1)
        ni = b.net_income if b.net_income is not None else sika_ni.get(b.year)
        eq, ta = b.equity, b.total_assets
        avg = (eq + prev.equity) / 2 if eq is not None and prev is not None and prev.equity is not None else None
        base, basis = (avg, "moyenne") if avg and avg > 0 else ((eq, "fin d'exercice") if eq and eq > 0 else (None, None))
        net_debt = (b.financial_debt + (b.cash_liabilities or 0) - (b.cash_assets or 0)) if b.financial_debt is not None else None
        notes = []
        if b.net_income is not None and sika_ni.get(b.year) and abs(sika_ni[b.year]) > 1 and abs(b.net_income / sika_ni[b.year] - 1) > 0.10:
            notes.append("résultat net du PDF différent de celui de Sika (périmètre social / consolidé ?)")
        if eq is not None and eq <= 0:
            notes.append("capitaux propres négatifs ou nuls : ROE non calculé")
        if b.from_previous_column:
            notes.append("lu dans la colonne N-1 d'un état plus récent")
        out.append(BalanceYear(
            year=b.year, framework=b.framework, scope=b.scope, total_assets=ta, equity=eq, financial_debt=b.financial_debt,
            cash_assets=b.cash_assets, cash_liabilities=b.cash_liabilities, net_income=ni, net_debt=net_debt,
            roe=_ratio(ni, base), roe_basis=basis if base else None, roa=_ratio(ni, ta),
            equity_ratio=_ratio(eq, ta), leverage=(ta / eq if ta and eq and eq > 0 else None),
            debt_to_equity=(b.financial_debt / eq if b.financial_debt is not None and eq and eq > 0 else None),
            net_debt_to_equity=(net_debt / eq if net_debt is not None and eq and eq > 0 else None),
            note="; ".join(notes) or None))
    return out


def _latest_close(db: Session, instrument_id: int) -> float | None:
    d = db.scalar(select(func.max(MarketPrice.session_date)).where(MarketPrice.instrument_id == instrument_id))
    return None if d is None else db.scalar(select(MarketPrice.close).where(
        MarketPrice.instrument_id == instrument_id, MarketPrice.session_date == d))


@router.get("/fundamentals/{ticker}", response_model=FundamentalsOut)
def fundamentals(ticker: str, db: Session = Depends(get_db)):
    inst = get_instrument_or_404(db, ticker)
    rows = db.scalars(select(FinancialStatement).where(FinancialStatement.ticker == inst.ticker)).all()
    try:
        bal_rows = db.scalars(select(BalanceSheet).where(BalanceSheet.ticker == inst.ticker)).all()
    except SQLAlchemyError:  # table bilans absente : python -m scripts.init_db
        db.rollback()
        bal_rows = []
    balance = build_balance(bal_rows, {r.year: r.net_income for r in rows if r.net_income is not None}) if bal_rows else []
    balance_hint = None if balance else ("Bilan non collecté pour ce titre. Lancer : python -m scripts.collect_daily --steps etats_financiers "
                                         "(premier chargement : --doc-pages 120 --doc-max-new 2000), puis python -m scripts.parse_financial_statements")
    divs = dividend_map(db).get(inst.ticker)
    if not rows and not balance and not divs:
        hint = ("Un indice n'a pas de comptes d'entreprise." if inst.instrument_type == "indice" else
                "Aucun chiffre collecté pour ce titre. Lancer : python -m scripts.collect_daily --steps financials")
        return FundamentalsOut(ticker=inst.ticker, available=False, hint=hint)
    years = extend_years(build_years(rows, divs), bal_rows, divs)
    try:
        split = db.scalar(select(func.count()).select_from(CorporateAction).where(CorporateAction.instrument_id == inst.id)) or 0
    except SQLAlchemyError:
        db.rollback()
        split = 0
    estimate_eps(years, bal_rows, has_split=split > 0)
    if not years:   # ni Sika, ni bilan, ni dividende
        return FundamentalsOut(ticker=inst.ticker, available=False, balance=balance, last_close=_latest_close(db, inst.id),
                               hint="Chiffre d'affaires et résultat net non collectés (python -m scripts.collect_daily --steps financials).")
    close = _latest_close(db, inst.id)
    sika_years = [y for y in years if (y.eps is not None and not y.eps_estimated) or y.revenue is not None]
    last = sika_years[-1] if sika_years else None   # ratios par action : dernier exercice Sika seulement (BNPA connu)
    shares = last.net_income * 1e6 / last.eps if last and last.net_income and last.eps else None
    label = next((r.revenue_label for r in sorted(rows, key=lambda r: -r.year) if r.revenue_label), None)
    div_last = next((y for y in reversed(years) if y.dividend_ps is not None), None)
    r0, r1, rs = _span(years, "revenue")
    n0, n1, ns = _span(years, "net_income")
    return FundamentalsOut(
        ticker=inst.ticker, available=True, revenue_label=label, last_close=close,
        per=_ratio(close, last.eps, 1.0) if last else None,
        dividend_yield=_ratio(div_last.dividend_ps, close) if div_last else None,
        implied_shares=shares, market_cap=(close * shares / 1e6 if close and shares else None),
        revenue_cagr=_cagr(r0, r1, rs), net_income_cagr=_cagr(n0, n1, ns),
        years=years, balance=balance, balance_hint=balance_hint)


@router.get("/fundamentals", response_model=list[FundamentalSummary])
def fundamentals_overview(db: Session = Depends(get_db)):
    """Une ligne par société : ratios du dernier exercice (alimente les colonnes PER / rendement de l'écran Marché)."""
    last = (select(MarketPrice.instrument_id, func.max(MarketPrice.session_date).label("d"))
            .group_by(MarketPrice.instrument_id).subquery())
    closes = dict(db.execute(select(Instrument.ticker, MarketPrice.close)
                             .join(last, last.c.instrument_id == Instrument.id)
                             .join(MarketPrice, (MarketPrice.instrument_id == Instrument.id) & (MarketPrice.session_date == last.c.d))).all())
    by_ticker: dict[str, list[FinancialStatement]] = {}
    for r in db.scalars(select(FinancialStatement)):
        by_ticker.setdefault(r.ticker, []).append(r)
    bal_by: dict[str, list[BalanceSheet]] = {}
    try:
        for b in db.scalars(select(BalanceSheet)):
            bal_by.setdefault(b.ticker, []).append(b)
    except SQLAlchemyError:  # table bilans absente : python -m scripts.init_db
        db.rollback()
    divs = dividend_map(db)
    out = []
    for t, rows in sorted(by_ticker.items()):
        y = build_years(rows, divs.get(t))[-1]
        c = closes.get(t)
        bal = build_balance(bal_by[t], {r.year: r.net_income for r in rows if r.net_income is not None})[-1] if t in bal_by else None
        out.append(FundamentalSummary(ticker=t, year=y.year, per=_ratio(c, y.eps, 1.0), dividend_yield=_ratio(y.dividend_ps, c),
                                      payout=y.payout, net_margin=y.net_margin, revenue_growth=y.revenue_growth,
                                      net_income_growth=y.net_income_growth, roe=bal.roe if bal else None,
                                      debt_to_equity=bal.debt_to_equity if bal else None))
    return out
