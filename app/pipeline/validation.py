"""Contrôle qualité et normalisation des cours.

Reprend et améliore `brvm_backend.services.ingestion.normalize_prices`.

Ce qui était déjà bon (conservé) : gestion de la colonne ISO `date_parsed`, détection des indices
par le préfixe BRVM, rejet des cours <= 0, dédoublonnage.
Ce qui a été corrigé :
  * les colonnes open/high/low absentes étaient remplies avec 0 (faux prix) -> elles restent vides ;
  * rien n'était signalé : on produit maintenant un rapport qualité (lignes rejetées / alertes) ;
  * le ticker n'était pas normalisé (SNTS.sn vs SNTS.SN).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

# Variantes de noms de colonnes rencontrées dans les sources -> nom canonique.
COLUMN_ALIASES = {
    "symbol": "ticker", "code": "ticker", "symbole": "ticker",
    "adj close": "close", "cloture": "close", "clôture": "close",
    "ouverture": "open", "haut": "high", "bas": "low",
    "date_parsed": "session_date",
}
REQUIRED = ("ticker", "session_date", "close")
NUMERIC = ("open", "high", "low", "close", "volume")
JUMP_ALERT = 0.35  # variation journalière au-delà de laquelle on signale (opération sur titre ?)


@dataclass
class QualityReport:
    """Résumé du contrôle qualité d'un lot de cours."""

    rows_in: int = 0
    rows_out: int = 0
    dropped: dict[str, int] = field(default_factory=dict)   # lignes supprimées, par motif
    warnings: dict[str, int] = field(default_factory=dict)  # lignes conservées mais suspectes

    def summary(self) -> str:
        d = ", ".join(f"{k}={v}" for k, v in self.dropped.items() if v) or "aucune"
        w = ", ".join(f"{k}={v}" for k, v in self.warnings.items() if v) or "aucune"
        return f"{self.rows_in} lignes lues -> {self.rows_out} conservées | rejets : {d} | alertes : {w}"


def normalize_ticker(value: object) -> str:
    """'  snts.sn ' -> 'SNTS.SN'."""
    return str(value).strip().upper()


# Indices ne commençant pas par « BRVM » (capitalisation BRVM, indices calculés par Sika).
OTHER_INDEX_CODES = {"CAPIBRVM", "SIKAIDX", "SIKATR"}


def infer_instrument_type(ticker: str) -> str:
    """Les indices commencent par BRVM (BRVMC, BRVM30, BRVM-CB...) ou figurent dans OTHER_INDEX_CODES. Le reste = action."""
    t = ticker.upper()
    return "indice" if t.startswith("BRVM") or t.split(".")[0] in OTHER_INDEX_CODES else "action"


def split_ticker(ticker: str) -> tuple[str, str | None]:
    """'SNTS.SN' -> ('SNTS', 'SN') ; 'BRVMC' -> ('BRVMC', None)."""
    code, _, country = ticker.partition(".")
    return code, (country or None)


def _parse_dates(frame: pd.DataFrame) -> pd.Series:
    """Dates ISO (colonne `date_parsed`) en priorité, sinon format français jour/mois/année."""
    if "session_date" in frame.columns:
        raw = frame["session_date"]
    elif "date" in frame.columns:
        raw = frame["date"]
    else:
        raise ValueError("Colonne de date absente (attendu : session_date, date_parsed ou date).")
    parsed = pd.to_datetime(raw, format="%Y-%m-%d", errors="coerce")
    missing = parsed.isna()
    if missing.any():  # repli : 03/01/2020 = 3 janvier 2020 (jour en premier)
        parsed[missing] = pd.to_datetime(raw[missing], dayfirst=True, errors="coerce")
    return parsed.dt.normalize()


def clean_prices(frame: pd.DataFrame) -> tuple[pd.DataFrame, QualityReport]:
    """Valide un DataFrame de cours. Retourne (données propres, rapport qualité).

    Colonnes de sortie : ticker, session_date, open, high, low, close, volume (+ source si fournie).
    """
    report = QualityReport(rows_in=len(frame))
    df = frame.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    # Si le CSV contient `date` (JJ/MM/AAAA) ET `date_parsed` (ISO), on garde l'ISO.
    if "date_parsed" in df.columns and "date" in df.columns:
        df = df.drop(columns=["date"])
    df = df.rename(columns={k: v for k, v in COLUMN_ALIASES.items() if k in df.columns})

    df["session_date"] = _parse_dates(df)
    missing_cols = [c for c in ("ticker", "close") if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Colonnes obligatoires absentes : {missing_cols}")

    df["ticker"] = df["ticker"].map(normalize_ticker)
    for col in NUMERIC:
        # Colonne absente -> NaN (et non 0 comme avant : un prix à 0 est une fausse donnée).
        df[col] = pd.to_numeric(df[col], errors="coerce") if col in df.columns else float("nan")

    # --- Rejets -----------------------------------------------------------------------------
    def drop(mask: pd.Series, reason: str) -> None:
        nonlocal df
        report.dropped[reason] = int(mask.sum())
        df = df[~mask]

    drop(df["ticker"].isin(["", "NAN", "NONE"]) | df["session_date"].isna(), "ticker_ou_date_invalide")
    drop(df["close"].isna() | (df["close"] <= 0), "cloture_invalide")
    # Un open/high/low négatif ou nul est une erreur de saisie : on vide la case, on garde la ligne.
    for col in ("open", "high", "low"):
        df.loc[df[col] <= 0, col] = float("nan")
    df["volume"] = df["volume"].fillna(0).clip(lower=0)
    # Doublons (même titre, même jour) : on garde la dernière occurrence.
    dup = df.duplicated(["ticker", "session_date"], keep="last")
    drop(dup, "doublon")

    df = df.sort_values(["ticker", "session_date"]).reset_index(drop=True)

    # --- Alertes (lignes conservées) ---------------------------------------------------------
    report.warnings["week_end"] = int((df["session_date"].dt.dayofweek >= 5).sum())
    top = df[["open", "close"]].max(axis=1)
    bottom = df[["open", "close"]].min(axis=1)
    report.warnings["ohlc_incoherent"] = int(((df["high"] < top) | (df["low"] > bottom)).sum())
    jump = df.groupby("ticker")["close"].pct_change().abs()
    report.warnings["saut_cours"] = int((jump > JUMP_ALERT).sum())

    keep = ["ticker", "session_date", "open", "high", "low", "close", "volume"]
    if "source" in df.columns:
        keep.append("source")
    out = df[keep]
    report.rows_out = len(out)
    return out, report


def validate_prices(frame: pd.DataFrame) -> pd.DataFrame:
    """Version simplifiée : retourne uniquement les données propres."""
    return clean_prices(frame)[0]
