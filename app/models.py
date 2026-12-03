"""Schéma relationnel (Data Warehouse).

Tables demandées par le cahier des charges :
  - Table_Cours      -> market_prices
  - Table_Actualites -> news_articles
  - Table_Macro      -> macro_indicators   (absente du socle de départ, ajoutée ici)
Plus : instruments (référentiel) et model_runs (traçabilité des modèles entraînés).

Choix de conception
  * `market_prices` est unique sur (instrument_id, session_date) : UNE valeur par titre et
    par séance. Le socle de départ incluait `source` dans la clé, ce qui autorisait deux
    cours différents pour le même jour et faussait ensuite les indicateurs. La provenance
    reste enregistrée dans `source`.
  * Les tickers sont stockés en MAJUSCULES (ex. SNTS.SN) : les CSV mélangent `SNTS.sn` et
    `BRVMC`, et l'API faisait `.upper()` sans que la base ne soit normalisée -> 404 garantis.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (BigInteger, CheckConstraint, Date, DateTime, Float, ForeignKey,
                        Index, Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Horodatage UTC (naïf, pour rester portable entre SQLite et PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Instrument(Base):
    """Référentiel : actions, obligations et indices."""

    __tablename__ = "instruments_financiers"
    __table_args__ = (
        CheckConstraint("instrument_type IN ('action','obligation','indice')", name="ck_instrument_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), unique=True, index=True)  # ex. SNTS.SN
    code: Mapped[str] = mapped_column(String(20))                              # ex. SNTS
    country: Mapped[str | None] = mapped_column(String(5), nullable=True)      # ex. SN (suffixe du ticker)
    instrument_type: Mapped[str] = mapped_column(String(12), default="action")
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(100), nullable=True)

    prices: Mapped[list["MarketPrice"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")


class CorporateAction(Base):
    """Opération sur titres (fractionnement). Sert à ajuster l'historique avant tout calcul.

    Exemple : SNTS.SN, 2026-10-26, ratio = 10  (10 actions nouvelles pour 1 ancienne) :
    les cours antérieurs sont divisés par 10 et les volumes multipliés par 10.
    """

    __tablename__ = "operations_sur_titres"
    __table_args__ = (UniqueConstraint("instrument_id", "action_date", "kind", name="uq_action"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments_financiers.id", ondelete="CASCADE"), index=True)
    action_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20), default="split")
    ratio: Mapped[float] = mapped_column(Float)  # actions nouvelles pour 1 ancienne
    source: Mapped[str] = mapped_column(String(120), default="manuel")
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class MarketPrice(Base):
    """Cours journaliers (OHLCV + variation en %)."""

    __tablename__ = "cours_marche"
    __table_args__ = (
        UniqueConstraint("instrument_id", "session_date", name="uq_price_instrument_date"),
        Index("ix_price_instrument_date", "instrument_id", "session_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments_financiers.id", ondelete="CASCADE"))
    session_date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)  # BigInteger : Sonatel dépasse 2 M de titres/jour
    variation: Mapped[float | None] = mapped_column(Float, nullable=True)  # % vs séance précédente
    source: Mapped[str] = mapped_column(String(120), default="unknown")
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    instrument: Mapped[Instrument] = relationship(back_populates="prices")


class NewsArticle(Base):
    """Actualités financières (Sika Finance, flux RSS...)."""

    __tablename__ = "articles_actualites"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)  # sha256 : détecte les doublons de contenu
    title: Mapped[str] = mapped_column(String(500))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    section: Mapped[str | None] = mapped_column(String(100), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    ticker: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    sentiment: Mapped[float | None] = mapped_column(Float, nullable=True)       # [-1, +1]
    sentiment_model: Mapped[str | None] = mapped_column(String(50), nullable=True)  # versionne la méthode


class MacroIndicator(Base):
    """Indicateurs macro-économiques UEMOA (BCEAO : taux directeur, inflation, PIB...)."""

    __tablename__ = "indicateurs_macro"
    __table_args__ = (UniqueConstraint("indicator", "country", "period_date", name="uq_macro"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    indicator: Mapped[str] = mapped_column(String(80), index=True)  # ex. taux_directeur
    country: Mapped[str] = mapped_column(String(20), default="UEMOA")
    period_date: Mapped[date] = mapped_column(Date, index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source: Mapped[str | None] = mapped_column(String(120), nullable=True)


class ModelRun(Base):
    """Trace de chaque entraînement : permet de comparer les modèles dans le temps."""

    __tablename__ = "executions_modeles"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), index=True)
    horizon: Mapped[int] = mapped_column(Integer)
    model_name: Mapped[str] = mapped_column(String(50))
    artifact_path: Mapped[str] = mapped_column(String(1000))
    n_train: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    mape: Mapped[float | None] = mapped_column(Float, nullable=True)
    skill_vs_naive: Mapped[float | None] = mapped_column(Float, nullable=True)  # >0 : bat la baseline
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Document(Base):
    """Documents officiels (PDF) : bulletins de la cote, avis, communiqués de sociétés, rapports...

    Le texte extrait sert au NLP (étape 4). `needs_ocr` signale un PDF scanné sans texte exploitable.
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(50))                 # brvm | sika_finance
    doc_type: Mapped[str] = mapped_column(String(50), index=True)   # boc, avis, communique_societe, ...
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ticker: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_ocr: Mapped[bool] = mapped_column(default=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Dividend(Base):
    """Dividendes par société et par exercice (tableau historique de Sika Finance). Une ligne = (société, année)."""

    __tablename__ = "dividendes"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)       # sha256(société|année) : idempotence
    company: Mapped[str] = mapped_column(String(200))
    ticker: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)          # exercice (Div. 2024 -> 2024)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)  # FCFA par action
    yield_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(50), default="sika_finance")
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaidDividend(Base):
    """Dividende par action lu dans les documents officiels de la BRVM (calendriers de paiement, AG, communiqués), ramené à l'échelle des
    cours ajustés. Complète `dividendes` (Sika) pour les exercices manquants et apporte les vraies dates de paiement. Une ligne = (titre, exercice)."""

    __tablename__ = "dividendes_verses"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)        # ticker|exercice : idempotence
    ticker: Mapped[str] = mapped_column(String(30), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)           # exercice
    net_per_share: Mapped[float] = mapped_column(Float)              # FCFA, net de retenue, échelle des cours ajustés
    gross_per_share: Mapped[float | None] = mapped_column(Float, nullable=True)
    ex_date: Mapped[date | None] = mapped_column(Date, nullable=True)       # détachement (ex-dividende)
    pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)      # paiement
    scale_factor: Mapped[int] = mapped_column(Integer, default=1)    # montant du document / facteur = montant ajusté
    scale_status: Mapped[str] = mapped_column(String(20), default="sika")
    source: Mapped[str] = mapped_column(String(30))                  # calendrier | ag | communique | avis
    doc_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FinancialStatement(Base):
    """Chiffres publiés par exercice (Sika Finance) : chiffre d'affaires (PNB pour les banques), résultat net, BNPA,
    dividende par action. Montants en millions de FCFA ; BNPA et dividende en FCFA par action."""

    __tablename__ = "etats_financiers_sika"
    __table_args__ = (UniqueConstraint("ticker", "year", name="uq_financial_ticker_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), index=True)
    year: Mapped[int] = mapped_column(Integer)
    revenue: Mapped[float | None] = mapped_column(Float, nullable=True)         # M FCFA
    revenue_label: Mapped[str | None] = mapped_column(String(40), nullable=True)  # « Chiffre d'affaires » ou « PNB »
    net_income: Mapped[float | None] = mapped_column(Float, nullable=True)      # M FCFA
    eps: Mapped[float | None] = mapped_column(Float, nullable=True)             # BNPA, FCFA
    dividend_ps: Mapped[float | None] = mapped_column(Float, nullable=True)     # FCFA
    source: Mapped[str] = mapped_column(String(50), default="sika_finance")
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BalanceSheet(Base):
    """Bilan résumé par exercice, lu dans les états financiers PDF de la BRVM. Montants en millions de FCFA.
    Une banque n'a pas de « dettes financières » au sens SYSCOHADA : le champ reste vide."""

    __tablename__ = "bilans"
    __table_args__ = (UniqueConstraint("ticker", "year", name="uq_balance_ticker_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), index=True)
    year: Mapped[int] = mapped_column(Integer)
    total_assets: Mapped[float | None] = mapped_column(Float, nullable=True)
    equity: Mapped[float | None] = mapped_column(Float, nullable=True)            # capitaux propres
    financial_debt: Mapped[float | None] = mapped_column(Float, nullable=True)    # dettes financières
    cash_assets: Mapped[float | None] = mapped_column(Float, nullable=True)       # trésorerie-actif
    cash_liabilities: Mapped[float | None] = mapped_column(Float, nullable=True)  # trésorerie-passif (découverts)
    net_income: Mapped[float | None] = mapped_column(Float, nullable=True)        # résultat net du même état
    framework: Mapped[str] = mapped_column(String(12), default="syscohada")       # syscohada | ifrs | bancaire
    scope: Mapped[str] = mapped_column(String(10), default="social")             # social | consolide
    from_previous_column: Mapped[bool] = mapped_column(default=False)             # lu dans la colonne N-1 d'un état plus récent
    doc_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CollectionRun(Base):
    """Journal d'exécution de la collecte (supervision : que s'est-il passé cette nuit ?)."""

    __tablename__ = "journal_collecte"

    id: Mapped[int] = mapped_column(primary_key=True)
    step: Mapped[str] = mapped_column(String(50), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="en_cours")   # ok | partiel | erreur
    n_items: Mapped[int] = mapped_column(default=0)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class MacroObservation(Base):
    """Séries macro-financières en format long : une ligne = (série, date d'observation).

    Sources : PDF BCEAO (taux directeurs, marché interbancaire). Taux en % ; montants en millions de FCFA.
    `obs_date` est la fin de la période observée ; `period_start` son début (séries hebdomadaires).
    Attention en modélisation : une valeur n'est publiée qu'après `obs_date` (voir étape 5, décalage de publication).
    """

    __tablename__ = "observations_macro"
    __table_args__ = (UniqueConstraint("series", "obs_date", name="uq_macro_series_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    series: Mapped[str] = mapped_column(String(60), index=True)
    obs_date: Mapped[date] = mapped_column(Date, index=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20), default="%")
    source: Mapped[str] = mapped_column(String(30), default="bceao")
    doc_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TextMention(Base):
    """Société citée dans un texte : un article (kind='article') ou un document (kind='document') peut citer plusieurs titres."""

    __tablename__ = "mentions_textuelles"
    __table_args__ = (
        UniqueConstraint("kind", "ref_id", "ticker", name="uq_mention"),
        Index("ix_mention_ticker", "ticker", "kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))          # article | document
    ref_id: Mapped[int] = mapped_column()                  # id dans news_articles ou documents (pas de FK : deux tables)
    ticker: Mapped[str] = mapped_column(String(30))
    n_mentions: Mapped[int] = mapped_column(default=1)
    in_title: Mapped[bool] = mapped_column(default=False)
    is_main: Mapped[bool] = mapped_column(default=False)   # titre principal du texte


class Bond(Base):
    """Caractéristiques d'un emprunt obligataire coté à la BRVM (une ligne par instrument de type « obligation »).

    Taux et années d'émission/échéance sont lus dans le NOM de l'emprunt (« TPCI 5,65% 2022-2029 ») : la colonne
    « date de maturité » du site est vide. Une valeur absente reste NULL, jamais devinée.
    """

    __tablename__ = "obligations"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments_financiers.id", ondelete="CASCADE"), unique=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)      # ex. TPCI.O78
    name: Mapped[str] = mapped_column(String(200))
    issuer: Mapped[str | None] = mapped_column(String(100), nullable=True)      # préfixe du code (TPCI, CRRH, BIDC...)
    category: Mapped[str | None] = mapped_column(String(12), nullable=True)     # etat | prive | regional
    coupon_rate: Mapped[float | None] = mapped_column(Float, nullable=True)     # % annuel
    issue_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    maturity_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_date_raw: Mapped[str | None] = mapped_column(String(20), nullable=True)   # tel qu'affiché par la BRVM (peu fiable)
    periodicity: Mapped[str | None] = mapped_column(String(15), nullable=True)  # annuel | semestriel | trimestriel
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BondQuote(Base):
    """Instantané quotidien de la page « cours des obligations » : cours en valeur, coupon couru, dernier coupon."""

    __tablename__ = "cotations_obligations"
    __table_args__ = (UniqueConstraint("bond_id", "quote_date", name="uq_bondquote_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bond_id: Mapped[int] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    quote_date: Mapped[date] = mapped_column(Date, index=True)                  # jour de la collecte
    price_value: Mapped[float | None] = mapped_column(Float, nullable=True)     # FCFA (pas un % du nominal)
    accrued_coupon: Mapped[float | None] = mapped_column(Float, nullable=True)  # FCFA
    last_coupon_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_coupon_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BondPayment(Base):
    """Avis de paiement d'intérêts / de remboursement de capital publiés par la BRVM (échéancier réel)."""

    __tablename__ = "paiements_obligations"
    __table_args__ = (UniqueConstraint("avis_url", name="uq_bondpayment_url"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bond_id: Mapped[int | None] = mapped_column(ForeignKey("obligations.id", ondelete="SET NULL"), nullable=True, index=True)
    code: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)   # lu dans le nom du fichier
    bond_name: Mapped[str] = mapped_column(String(200))
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    ex_coupon_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pays_interest: Mapped[bool] = mapped_column(default=True)
    repays_capital: Mapped[bool] = mapped_column(default=False)
    periodicity: Mapped[str | None] = mapped_column(String(15), nullable=True)
    avis_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avis_url: Mapped[str] = mapped_column(String(500))
    interest_amount: Mapped[float | None] = mapped_column(Float, nullable=True)       # FCFA par titre (lu dans l'avis)
    capital_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class IntradayQuote(Base):
    """Cotation en cours de séance (instantané de la page Sika, une ligne à chaque changement de cours ou de volume).

    Table de travail : le cours officiel de la séance reste celui de `cours_marche`, écrit à la clôture."""

    __tablename__ = "cours_intraday"
    __table_args__ = (Index("ix_intraday_instrument_time", "instrument_id", "quoted_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments_financiers.id", ondelete="CASCADE"))
    quoted_at: Mapped[datetime] = mapped_column(DateTime, index=True)           # UTC naïf (= heure d'Abidjan)
    last: Mapped[float] = mapped_column(Float)                                  # dernier cours
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)                  # volume cumulé de la séance (titres)
    variation: Mapped[float | None] = mapped_column(Float, nullable=True)       # % vs clôture précédente (donné par Sika)
