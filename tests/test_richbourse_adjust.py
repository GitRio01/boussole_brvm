from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.models import CorporateAction, MarketPrice
from app.pipeline.adjust import adjust_for_splits, detect_jump_candidates, load_adjusted_history
from app.pipeline.loaders import upsert_corporate_actions, upsert_prices
from app.pipeline.validation import clean_prices
from app.scrapers.richbourse import (RichbourseScraper, parse_french_date, parse_history_html, parse_number,
                                     parse_splits_html)
from scripts.collect_richbourse import collect_one
from tests.conftest import synthetic_prices

HISTORY_HTML = """<html><body><table>
<tr><th>Date</th><th>Variation (%)</th><th>Valeur (FCFA)</th><th>Cours ajusté</th><th>Volume ajusté</th><th>Cours normal</th><th>Volume normal</th></tr>
<tr><td>20/11/2026</td><td>-1,22 %</td><td>2 988 573 270</td><td>4 040</td><td>738 457</td><td>4 040</td><td>738 457</td></tr>
<tr><td>19/11/2026</td><td>-0,24 %</td><td>585 134 595</td><td>4 090</td><td>144 869</td><td>4 090</td><td>144 869</td></tr>
<tr><td>18/11/2026</td><td>-0,24 %</td><td>363 631 215</td><td>4 100</td><td>88 785</td><td>4 100</td><td>88 785</td></tr>
<tr><td>17/11/2026</td><td>-0,84 %</td><td>253 957 060</td><td>4 110</td><td>61 469</td><td>4 110</td><td>61 469</td></tr>
<tr><td>16/11/2026</td><td>+0,85 %</td><td>528 913 140</td><td>4 145</td><td>130 248</td><td>4 145</td><td>130 248</td></tr>
</table></body></html>"""

SPLIT_HTML = """<table><tr><th>Date</th><th>Parité</th><th>Fichier</th></tr>
<tr><td>26 Octobre 2026</td><td>10 actions nouvelles pour 1 action ancienne</td><td>doc</td></tr>
<tr><td>23 Novembre 2012</td><td>10 actions nouvelles pour 1 action ancienne</td><td>doc</td></tr></table>"""


def test_number_and_date_parsing():
    assert parse_number("2 988 573 270") == 2988573270 and parse_number("4 040") == 4040
    assert parse_number("") is None
    assert parse_french_date("26 Octobre 2026") == date(2026, 10, 26)
    assert parse_french_date("20/11/2026") == date(2026, 11, 20)
    assert parse_french_date("n'importe quoi") is None


def test_parse_history_uses_raw_columns():
    df = parse_history_html(HISTORY_HTML)
    assert len(df) == 5 and df["close"].tolist() == [4040, 4090, 4100, 4110, 4145]
    assert df["session_date"].iloc[0] == pd.Timestamp("2026-11-20") and df["volume"].iloc[0] == 738457


def test_parse_history_unknown_structure_is_empty_not_crash():
    assert parse_history_html("<html><body>rien</body></html>").empty


def test_parse_splits():
    s = parse_splits_html(SPLIT_HTML)
    assert [(a["action_date"], a["ratio"]) for a in s] == [(date(2026, 10, 26), 10.0), (date(2012, 11, 23), 10.0)]


def test_adjust_for_splits_scales_before_only():
    df = pd.DataFrame({"session_date": ["2026-10-23", "2026-10-26"], "close": [44700.0, 4470.0],
                       "volume": [100, 1000]})
    out = adjust_for_splits(df, [(date(2026, 10, 26), 10.0)])
    assert out["close"].tolist() == [4470.0, 4470.0] and out["volume"].tolist() == [1000, 1000]
    assert np.isclose(np.log(out["close"].iloc[1] / out["close"].iloc[0]), 0)   # plus de faux -90 %


def test_jump_detection_flags_integer_ratio():
    df = pd.DataFrame({"session_date": pd.bdate_range("2026-01-01", periods=4), "close": [100, 101, 10.1, 10.2]})
    c = detect_jump_candidates(df)
    assert len(c) == 1 and bool(c["ratio_entier_proche"].iloc[0])


def test_scraper_pagination_stops_at_start(monkeypatch):
    pages = {1: HISTORY_HTML, 2: HISTORY_HTML.replace("2026", "2025")}
    calls = []

    class R:  # faux Response
        def __init__(self, text): self.text = text

    s = RichbourseScraper()
    monkeypatch.setattr(s, "get", lambda url: (calls.append(url), R(pages.get(int(url.split("page=")[1]), "")))[1])
    out = s.fetch_prices("SNTS.SN", start=date(2026, 11, 18))
    assert len(calls) == 1 and out["session_date"].min() == pd.Timestamp("2026-11-18")  # arrêt dès la page 1
    assert "/historique/SNTS?page=1" in calls[0]


def test_incremental_collection_keeps_variation_and_is_idempotent(db, monkeypatch):
    base = synthetic_prices(30, "SNTS.SN", seed=1)
    clean, _ = clean_prices(base)
    upsert_prices(db, clean, "csv")
    last = base["session_date"].max()
    new_dates = pd.bdate_range(last - pd.Timedelta(days=4), periods=8)  # recouvre 3 séances existantes + 5 nouvelles
    fake = pd.DataFrame({"session_date": new_dates, "close": np.linspace(2000, 2100, len(new_dates)).round(),
                         "volume": 10})

    class FakeScraper:
        def fetch_splits(self, t): return [{"action_date": date(2026, 1, 1), "ratio": 10.0, "note": "t"}]
        def fetch_prices(self, t, start=None): return fake.copy()

    n, s = collect_one(db, FakeScraper(), "SNTS.SN", dry_run=False)
    n2, _ = collect_one(db, FakeScraper(), "SNTS.SN", dry_run=False)
    assert n == n2 == len(fake) - 1 and s == 1
    rows = db.scalars(select(MarketPrice).order_by(MarketPrice.session_date)).all()
    assert len({r.session_date for r in rows}) == len(rows)                       # pas de doublon
    assert all(r.variation is not None for r in rows[1:])                        # variation jamais effacée
    assert db.scalar(select(CorporateAction)).ratio == 10.0


def test_load_adjusted_history_applies_actions(db):
    frame = synthetic_prices(10, "SNTS.SN", seed=2)
    frame["close"] = [1000.0] * 5 + [100.0] * 5
    clean, _ = clean_prices(frame)
    upsert_prices(db, clean, "t")
    upsert_corporate_actions(db, "SNTS.SN", [{"action_date": frame["session_date"].iloc[5].date(), "ratio": 10.0}], "t")
    out = load_adjusted_history(db, "snts.sn")
    assert out["close"].tolist() == [100.0] * 10
