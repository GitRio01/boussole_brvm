import pandas as pd

from app.pipeline.validation import clean_prices, infer_instrument_type, validate_prices


def test_invalid_and_duplicate_rows_are_removed():
    data = pd.DataFrame([
        {"ticker": "AAA", "session_date": "2025-01-02", "close": 10},
        {"ticker": "AAA", "session_date": "2025-01-02", "close": 11},   # doublon : on garde le dernier
        {"ticker": "BBB", "session_date": "bad", "close": 8},           # date invalide
        {"ticker": "CCC", "session_date": "2025-01-03", "close": -1},   # cours négatif
    ])
    result, report = clean_prices(data)
    assert len(result) == 1 and result.iloc[0]["close"] == 11
    assert report.dropped["doublon"] == 1 and report.dropped["cloture_invalide"] == 1
    assert report.rows_in == 4 and report.rows_out == 1


def test_existing_history_schema_is_supported_and_iso_date_wins():
    raw = pd.DataFrame({"Date": ["03/01/2020"], "Open": [10], "High": [11], "Low": [9], "Close": [10.5],
                        "Volume": [100], "ticker": ["abjc.ci"], "date_parsed": ["2020-01-03"]})
    out = validate_prices(raw)
    assert out.iloc[0]["ticker"] == "ABJC.CI"
    assert out.iloc[0]["session_date"] == pd.Timestamp("2020-01-03")


def test_french_dates_are_parsed_day_first():
    out = validate_prices(pd.DataFrame({"date": ["03/01/2020"], "ticker": ["X"], "close": [5]}))
    assert out.iloc[0]["session_date"] == pd.Timestamp("2020-01-03")  # 3 janvier, pas 1er mars


def test_missing_ohlc_stay_empty_not_zero():
    out = validate_prices(pd.DataFrame({"session_date": ["2026-01-02"], "ticker": ["X"], "close": [10]}))
    assert out["open"].isna().all() and out["volume"].iloc[0] == 0


def test_quality_warnings():
    data = pd.DataFrame({"ticker": ["A", "A", "A"], "session_date": ["2026-01-02", "2026-01-03", "2026-01-04"],
                         "open": [10, 10, 10], "high": [11, 11, 8], "low": [9, 9, 9], "close": [10, 20, 10]})
    _, rep = clean_prices(data)
    assert rep.warnings["week_end"] == 2       # 03/01/2026 = samedi, 04/01/2026 = dimanche
    assert rep.warnings["ohlc_incoherent"] == 2  # close=20 > high=11 ; high=8 < close=10
    assert rep.warnings["saut_cours"] == 2       # +100 % puis -50 %


def test_instrument_type_detection():
    assert infer_instrument_type("BRVMC") == "indice" and infer_instrument_type("BRVM-CB") == "indice"
    assert infer_instrument_type("SNTS.SN") == "action"
