import pandas as pd
from sqlalchemy import func, select

from app.models import Instrument, MarketPrice, NewsArticle
from app.pipeline.loaders import load_news_csv, load_prices_csv


def _write_csv(tmp_path):
    p = tmp_path / "h.csv"
    pd.DataFrame({
        "Date": ["02/01/2020", "03/01/2020", "02/01/2020", "03/01/2020"],
        "Open": [10, 11, 100, 100], "High": [11, 12, 101, 101], "Low": [9, 10, 99, 99],
        "Close": [10, 11, 100, 100], "Volume": [5, 6, 7, 8], "ticker": ["abjc.ci", "abjc.ci", "BRVMC", "BRVMC"],
        "date_parsed": ["2020-01-02", "2020-01-03", "2020-01-02", "2020-01-03"],
    }).to_csv(p, index=False)
    return p


def test_import_is_idempotent(db, tmp_path):
    csv = _write_csv(tmp_path)
    r1 = load_prices_csv(db, csv)
    r2 = load_prices_csv(db, csv)          # deuxième import : aucun doublon
    assert r1.rows_stored == r2.rows_stored == 4 and r1.instruments == 2
    assert db.scalar(select(func.count()).select_from(MarketPrice)) == 4
    types = dict(db.execute(select(Instrument.ticker, Instrument.instrument_type)).all())
    assert types == {"ABJC.CI": "action", "BRVMC": "indice"}


def test_variation_is_computed_per_ticker(db, tmp_path):
    load_prices_csv(db, _write_csv(tmp_path))
    inst = db.scalar(select(Instrument).where(Instrument.ticker == "ABJC.CI"))
    rows = db.scalars(select(MarketPrice).where(MarketPrice.instrument_id == inst.id)
                      .order_by(MarketPrice.session_date)).all()
    assert rows[0].variation is None and abs(rows[1].variation - 10.0) < 1e-9


def test_news_import_with_sentiment(db, tmp_path):
    p = tmp_path / "n.csv"
    pd.DataFrame({"titre": ["Le bénéfice progresse", "Crise et pénurie"], "date": ["2026-10-14T08:00:00+00:00"] * 2,
                  "contenu": ["hausse record du dividende", "baisse et perte"], "section": ["brvm", "eco"],
                  "url": ["http://a/1", "http://a/2"]}).to_csv(p, index=False)
    assert load_news_csv(db, p) == 2
    assert load_news_csv(db, p) == 2       # relance : pas de doublon
    arts = {a.url: a for a in db.scalars(select(NewsArticle)).all()}
    assert len(arts) == 2 and arts["http://a/1"].sentiment > 0 > arts["http://a/2"].sentiment
