"""Schémas de réponse de l'API (contrat explicite avec le front React)."""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class StockOut(BaseModel):
    ticker: str
    code: str
    name: str | None = None   # nom complet de la société (None : inconnu)
    country: str | None
    instrument_type: str
    last_date: date | None
    last_close: float | None
    variation: float | None  # % de la dernière séance
    observations: int


class PriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    session_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: int
    variation: float | None


class NewsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source: str
    title: str
    url: str
    section: str | None
    published_at: datetime | None
    ticker: str | None
    sentiment: float | None


class PredictionOut(BaseModel):
    ticker: str
    horizon: int
    model: str
    last_date: date
    target_date: date
    last_close: float
    predicted_close: float
    lower_90: float
    upper_90: float
    skill_vs_naive: float  # > 0 : le modèle bat « le cours ne bouge pas » hors échantillon
    metrics: dict[str, float]
    trained_at: str
    interval_coverage: float | None = None  # part des cas réels tombés dans l'intervalle (dernier pli de validation)
    recent_documents: int = 0          # documents de la société publiés ces 7 derniers jours
    interval_widened: bool = False     # True : intervalle élargi de 20 % (agitation observée après publication)
    central_is_last_close: bool = False  # True : le modèle ne bat pas « le cours ne bouge pas » ; valeur centrale = dernier cours
    disclaimer: str = "Projection statistique indicative, non garantie. Ce n'est pas un conseil d'investissement."


class AlertOut(BaseModel):
    ticker: str
    doc_type: str
    title: str
    published_at: datetime
    url: str
    source: str


class EvaluationItem(BaseModel):
    ticker: str
    horizon: int
    model: str                # xgboost si le modèle bat « le cours ne bouge pas », sinon naive
    skill_vs_naive: float | None
    rmse: float | None
    trained_at: datetime


class EvaluationOut(BaseModel):
    n_models: int
    n_beating_naive: int
    median_skill: float | None
    note: str
    items: list[EvaluationItem]


class ScenarioOut(BaseModel):
    ticker: str
    horizon: int
    method: str = "scenario_historique"
    last_date: date
    target_date: date
    last_close: float
    predicted_close: float          # = dernier cours : aucune direction annoncée
    lower_90: float
    upper_90: float
    interval_coverage: float | None = None   # mesurée hors échantillon (30 % les plus récents)
    n_samples: int
    recent_documents: int = 0
    interval_widened: bool = False
    note: str = ("Scénario de risque : la valeur centrale est le dernier cours, l'intervalle vient de la distribution "
                 "historique des variations du titre sur ce nombre de séances. Ce n'est pas une prévision de direction.")
    disclaimer: str = "Projection statistique indicative, non garantie. Ce n'est pas un conseil d'investissement."


class EventOut(BaseModel):
    date: date
    kind: str            # ag | dividende | split | document
    label: str
    url: str | None = None


class MarketRow(BaseModel):
    ticker: str
    instrument_type: str
    last_date: date
    last_close: float
    variation: float | None
    previous_close: float | None = None   # cours de veille : clôture précédente du titre (ajustée des fractionnements)
    previous_date: date | None = None
    open: float | None = None             # cours d'ouverture de la dernière séance
    low: float | None = None              # cours bas de la dernière séance
    high: float | None = None             # cours haut de la dernière séance
    vol_20: float | None             # écart-type des rendements quotidiens, % (20 dernières séances)
    vol_60: float | None
    range_5: float | None            # amplitude ± attendue à 5 séances, % (90 %, hors élargissement)
    range_5_adjusted: float | None   # idem, élargie de 20 % si publication récente
    recent_documents: int
    interval_widened: bool


class FundamentalYear(BaseModel):
    year: int
    revenue: float | None            # M FCFA (chiffre d'affaires, ou PNB pour une banque)
    net_income: float | None         # M FCFA
    eps: float | None                # BNPA, FCFA
    dividend_ps: float | None        # FCFA par action
    revenue_growth: float | None     # % vs exercice précédent (calculé)
    net_income_growth: float | None
    net_margin: float | None         # % = résultat net / chiffre d'affaires
    payout: float | None             # % = dividende / BNPA
    eps_estimated: bool = False      # BNPA estimé (résultat net du bilan ÷ nombre d'actions actuel), jamais publié tel quel
    source: str | None = None        # Sika Finance, bilan PDF ou documents (exercices avant Sika)


class BalanceYear(BaseModel):
    year: int
    framework: str
    scope: str
    total_assets: float | None       # M FCFA
    equity: float | None
    financial_debt: float | None
    cash_assets: float | None
    cash_liabilities: float | None
    net_income: float | None         # M FCFA, lu dans le même état que le bilan (à défaut, Sika)
    net_debt: float | None           # dettes financières + trésorerie-passif - trésorerie-actif
    roe: float | None                # % = résultat net / capitaux propres moyens (fin d'exercice si N-1 absent)
    roe_basis: str | None            # "moyenne" | "fin d'exercice"
    roa: float | None                # % = résultat net / total actif
    equity_ratio: float | None       # % = capitaux propres / total actif (autonomie financière)
    leverage: float | None           # total actif / capitaux propres
    debt_to_equity: float | None     # dettes financières / capitaux propres
    net_debt_to_equity: float | None
    note: str | None = None


class FundamentalsOut(BaseModel):
    ticker: str
    available: bool
    revenue_label: str | None = None
    unit: str = "millions de FCFA"
    last_close: float | None = None
    per: float | None = None                 # cours actuel / BNPA du dernier exercice
    dividend_yield: float | None = None      # % = dernier dividende / cours actuel
    market_cap: float | None = None          # M FCFA, nombre de titres déduit de RN / BNPA
    implied_shares: float | None = None
    revenue_cagr: float | None = None        # % annuel sur la période couverte
    net_income_cagr: float | None = None
    years: list[FundamentalYear] = []
    balance: list[BalanceYear] = []
    balance_hint: str | None = None
    hint: str | None = None
    note: str = ("Source : fiche société de Sika Finance. PER, rendement, capitalisation, marge, croissance et payout sont "
                 "recalculés ici. Le bilan (ROE, endettement) vient des états financiers PDF de la BRVM ; les flux de trésorerie ne sont pas collectés.")


class FundamentalSummary(BaseModel):
    ticker: str
    year: int
    per: float | None
    dividend_yield: float | None
    payout: float | None
    net_margin: float | None
    revenue_growth: float | None
    net_income_growth: float | None
    roe: float | None = None
    debt_to_equity: float | None = None


# ----------------------------------------------------------------------------------- Secteurs
class SectorTitle(BaseModel):
    ticker: str
    name: str | None
    last_close: float
    variation: float | None          # % dernière séance
    perf_1m: float | None            # % sur ~30 jours calendaires
    perf_ytd: float | None           # % depuis le dernier cours de l'année précédente
    vol_60: float | None             # écart-type quotidien, %
    per: float | None
    dividend_yield: float | None
    roe: float | None


class SectorOut(BaseModel):
    name: str
    n_titles: int
    n_up: int
    n_down: int
    n_flat: int
    variation: float | None          # moyenne simple des variations du jour, %
    perf_1m: float | None
    perf_3m: float | None
    perf_ytd: float | None
    perf_1y: float | None
    perfs: dict[str, float | None] = {}   # toutes les périodes : 1d, 1w, 2w, 1m, 3m, 6m, ytd, 1y, 2y, 3y, 5y, 7y, 10y
    vol_60: float | None             # médiane
    per: float | None                # médiane (PER > 0)
    dividend_yield: float | None     # médiane
    roe: float | None                # médiane
    net_margin: float | None         # médiane
    turnover_20: float | None        # valeur échangée sur 20 séances, M FCFA
    best: str | None                 # meilleur titre sur 1 mois
    worst: str | None
    titles: list[SectorTitle]


class SectorsOut(BaseModel):
    as_of: date | None
    reference: dict[str, float | None]     # BRVM Composite : mêmes horizons
    sectors: list[SectorOut]
    note: str


# ----------------------------------------------------------------------------------- Simulation
class SimLine(BaseModel):
    ticker: str
    name: str | None
    sector: str | None
    price: float
    shares: int
    value: float                     # FCFA
    weight: float                    # % du portefeuille
    fees_buy: float
    lower_pct: float | None          # marge à 90 % de la ligne seule, % (horizon choisi)
    upper_pct: float | None


class SimPoint(BaseModel):
    date: date
    value: float


class SimCone(BaseModel):
    horizon: int
    date: date
    lower: float
    center: float
    upper: float


class SimulationOut(BaseModel):
    as_of: date
    horizon: int
    budget: float                    # somme des montants saisis
    invested: float                  # valeur des titres achetés
    fees_buy: float
    cash_left: float
    value_now: float
    net_if_sold: float               # après frais de vente
    breakeven_pct: float             # hausse nécessaire pour couvrir frais d'achat + de vente
    fee_rate_pct: float              # frais totaux par opération, %
    history_years_available: float
    annual_vol: float | None         # %
    max_drawdown: float | None       # % (fenêtre d'historique affichée)
    perf_window: float | None        # % sur la fenêtre affichée (portefeuille actuel rejoué dans le passé)
    interval_widened: bool
    estimation: str = "historique"   # « historique » (mesure directe) ou « volatilité » (repli, historique trop court)
    coverage: float | None
    n_samples: int
    lower: float
    upper: float
    lines: list[SimLine]
    history: list[SimPoint]
    cone: list[SimCone]
    line_lower_pct: float | None     # marge pondérée des lignes prises séparément
    line_upper_pct: float | None
    warnings: list[str]


# ----------------------------------------------------------------------------------- SGI
class SgiCondition(BaseModel):
    courtage_pct: float | None
    courtage_kind: str | None        # taux | max
    depot_min: float | None
    details: list[list[str]]
    source_label: str
    source_url: str


class SgiOut(BaseModel):
    id: int
    name: str
    country: str
    country_name: str
    address: str | None
    phone: str | None
    email: str | None
    website: str | None
    conditions: SgiCondition | None
    logo_id: str | None = None


class SgiFee(BaseModel):
    label: str
    rate_pct: float
    note: str


class SgiSource(BaseModel):
    label: str
    url: str


class SgiDirectory(BaseModel):
    updated: str
    common_fees: list[SgiFee]
    courtage_note: str
    opening_note: str
    sources: list[SgiSource]
    sgis: list[SgiOut]
