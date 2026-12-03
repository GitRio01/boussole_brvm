import numpy as np
import pandas as pd
import pytest

from app.models import CorporateAction, MarketPrice
from app.pipeline.loaders import load_prices_csv, replace_history, upsert_corporate_actions
from scripts.merge_sources import factor_steps, merge_one, read_richbourse


def _rich(dates, close, vol=100):
    return pd.DataFrame({"session_date": pd.to_datetime(dates), "r_close": close, "r_volume": vol})


def _sika(dates, close, vol=5):
    c = np.asarray(close, dtype=float)
    return pd.DataFrame({"session_date": pd.to_datetime(dates), "open": c, "high": c + 2, "low": c - 2,
                         "close": c, "volume": vol})


def test_unadjusted_split_in_sika_is_removed():
    """Cas ONTBF/PALC : Sika non ajusté d'un 2 pour 1 -> chute artificielle de 50 %."""
    d = pd.bdate_range("2017-10-02", periods=40)
    sika = _sika(d, [1000.0] * 20 + [500.0] * 20)          # saut -50 % le 21e jour
    rich = _rich(d, [500.0] * 40)                            # Richbourse : série continue
    out, info = merge_one(sika, rich, "XXXX.bf")
    assert np.allclose(out["close"], 500.0)
    assert info["sauts_sika_brut"] == 1 and info["sauts_fusion"] == 0
    assert info["recale"] and "x0.5" in info["paliers_facteur"]
    first = out.iloc[0]                                       # OHLC recalé dans les mêmes proportions
    assert first["open"] == 500.0 and first["high"] == 501.0 and first["low"] == 499.0


def test_richbourse_only_days_use_adjusted_close_as_is():
    rich = _rich(pd.bdate_range("2010-01-04", periods=30), [100.0] * 30)
    sika = _sika(pd.bdate_range("2010-01-25", periods=15), [100.0] * 15)
    out, info = merge_one(sika, rich, "XXXX.ci")
    early = out[out["source"] == "richbourse"]
    assert len(early) == 15 and (early["close"] == 100.0).all()
    assert early[["open", "high", "low"]].isna().all().all()  # OHLC non inventé
    assert info["n_richbourse_seul"] == 15 and not info["recale"]


def test_sika_only_days_get_nearest_factor_and_volume_from_richbourse():
    d = pd.bdate_range("2020-01-06", periods=25)
    out, _ = merge_one(_sika(d, [100.0] * 25, vol=5), _rich(d[:20], [50.0] * 20, vol=700), "XXXX.ci")
    assert (out["source"].iloc[:20] == "sika+richbourse").all() and (out["volume"].iloc[:20] == 700).all()
    tail = out.iloc[20:]
    assert (tail["source"] == "sika").all() and np.allclose(tail["close"], 50.0)   # facteur 0,5 prolongé
    assert (tail["volume"] == 5).all()


def test_no_common_days_keeps_sika_untouched_and_adds_richbourse():
    out, info = merge_one(_sika(pd.bdate_range("2020-01-06", periods=5), [10.0] * 5),
                          _rich(pd.bdate_range("2010-01-04", periods=5), [99.0] * 5), "XXXX.ci")
    assert info["n_communes"] == 0 and (out[out.source == "sika"]["close"] == 10.0).all()


def test_factor_steps_detects_plateaus():
    idx = pd.bdate_range("2020-01-01", periods=60)
    f = pd.Series([2.0] * 30 + [1.0] * 30, index=idx)
    assert factor_steps(f) == [("2020-01-01", 2.0, 30), (str(idx[30].date()), 1.0, 30)]


def test_read_richbourse_export_format(tmp_path):
    f = tmp_path / "Sonatel(SNTS).csv"
    f.write_text('﻿"Date","Variation","Valeur","Volume Devise Total","Cours Ajuste","Volume Ajuste Total","Cours Normal","Volume Normal Total"\n'
                 '"2026-11-20","3.27","36646930","36646930","2685","13978","2685","13978"\n'
                 '"2026-11-19","-3.7","1","1","0","9012","2600","9012"\n', encoding="utf-8")
    df = read_richbourse(f)
    assert len(df) == 1 and df["r_close"].iloc[0] == 2685          # cours 0 écarté


def test_read_richbourse_rejects_wrong_format(tmp_path):
    f = tmp_path / "x(AAA).csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="Richbourse"):
        read_richbourse(f)


def test_replace_history_clears_prices_and_actions(db, tmp_path):
    csv = tmp_path / "m.csv"
    d = pd.bdate_range("2024-01-01", periods=5)
    pd.DataFrame({"ticker": "SNTS.sn", "session_date": d, "close": [10.0] * 5, "volume": 1}).to_csv(csv, index=False)
    load_prices_csv(db, csv)
    upsert_corporate_actions(db, "SNTS.SN", [{"action_date": d[2].date(), "ratio": 10.0}], "manuel")
    assert replace_history(db, csv) == (5, 1)
    assert db.query(MarketPrice).count() == 0 and db.query(CorporateAction).count() == 0
