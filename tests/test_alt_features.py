import pytest
import numpy as np
import pandas as pd

from app.features import alternative as alt


def _sessions():
    return pd.Series(pd.to_datetime(["2025-01-06", "2025-01-07", "2025-01-08", "2025-02-20"]))


def test_text_features_no_leak_publication_day_excluded():
    ev = pd.DataFrame({"date": pd.to_datetime(["2025-01-07"]), "kind": ["article"], "sentiment": [0.5]})
    f = alt.text_features(_sessions(), ev, pd.DataFrame(columns=["date", "sentiment"]))
    assert list(f["news_n_7"][:4]) == [0, 0, 1, 0]        # publié le 7 -> utilisable à partir du 8, puis hors fenêtre
    assert f["news_sent_30"][2] == 0.5 and f["news_n_30"][3] == 0    # 20/02 : 44 jours plus tard


def test_documents_days_since():
    ev = pd.DataFrame({"date": pd.to_datetime(["2025-01-01"]), "kind": ["document"], "sentiment": [0.0]})
    f = alt.text_features(_sessions(), ev, pd.DataFrame(columns=["date", "sentiment"]))
    assert list(f["doc_n_30"][:3]) == [1, 1, 1] and f["doc_n_30"][3] == 0
    assert f["days_since_doc"][0] == 4                      # dispo le 2 janvier, séance du 6


def test_no_events_gives_zero_counts_and_nan_days():
    f = alt.text_features(_sessions(), pd.DataFrame(columns=["date", "kind", "sentiment"]),
                          pd.DataFrame(columns=["date", "sentiment"]))
    assert (f["news_n_7"] == 0).all() and f["days_since_doc"].isna().all()


def test_market_sentiment_window():
    mk = pd.DataFrame({"date": pd.to_datetime(["2025-01-05", "2025-01-06"]), "sentiment": [0.4, -0.2]})
    f = alt.text_features(_sessions(), pd.DataFrame(columns=["date", "kind", "sentiment"]), mk)
    assert f["mkt_news_n_7"][1] == 2 and abs(f["mkt_sent_7"][1] - 0.1) < 1e-9 and f["mkt_news_n_7"][0] == 1


def test_macro_publication_lag_and_nan_before_first_value():
    macro = pd.DataFrame({"series": ["bceao_taux_pret_marginal"] * 2 + ["bceao_tmm_mensuel"],
                          "obs_date": pd.to_datetime(["2024-10-01", "2025-01-07", "2024-12-31"]),
                          "value": [3.5, 3.25, 3.0]})
    f = alt.macro_features(_sessions(), macro)
    assert f["macro_taux_pm"][0] == 3.5 and f["macro_taux_pm"][1] == 3.5      # la baisse du 7/01 n'est connue que le 8
    assert f["macro_taux_pm"][2] == 3.25
    assert f["macro_tmm"][0] != f["macro_tmm"][0] and f["macro_tmm"][3] == 3.0   # NaN avant publication (31/12 + 30 j)
    assert f["macro_ib_taux"].isna().all()                                      # série absente -> NaN, pas 0


def test_alt_features_shape():
    f = alt.alt_features(_sessions(), pd.DataFrame(columns=["date", "kind", "sentiment"]),
                         pd.DataFrame(columns=["date", "sentiment"]), pd.DataFrame(columns=["series", "obs_date", "value"]))
    assert list(f.columns) == ["session_date"] + alt.ALT_FEATURES and len(f) == 4


def test_train_evaluate_with_extra_features_same_rows():
    from app.features.technical import ML_FEATURES
    from app.ml.train import build_dataset, evaluate
    from tests.conftest import synthetic_prices
    frame = synthetic_prices(n=500)[["session_date", "close", "volume"]]
    extra = alt.alt_features(frame["session_date"], pd.DataFrame(columns=["date", "kind", "sentiment"]),
                             pd.DataFrame(columns=["date", "sentiment"]), pd.DataFrame(columns=["series", "obs_date", "value"]))
    ds = build_dataset(frame, 5, extra)
    a = evaluate(ds, 5)
    b = evaluate(ds, 5, features=ML_FEATURES + alt.ALT_FEATURES)
    assert a["n_obs"] == b["n_obs"] and "skill_vs_naive" in b


def test_mixed_datetime_units_do_not_break_joins():
    """Base de données : dates en secondes / microsecondes selon la colonne ; pandas 3 refuse de les mélanger."""
    sessions = pd.Series(pd.to_datetime(["2025-01-06", "2025-01-07"]).astype("datetime64[s]"))
    macro = pd.DataFrame({"series": ["bceao_taux_pret_marginal"],
                          "obs_date": pd.to_datetime(["2024-10-01"]).astype("datetime64[us]"), "value": [3.5]})
    ev = pd.DataFrame({"date": pd.to_datetime(["2025-01-02"]).astype("datetime64[us]"), "kind": ["article"], "sentiment": [0.1]})
    f = alt.alt_features(sessions, ev, pd.DataFrame(columns=["date", "sentiment"]), macro)
    assert f["macro_taux_pm"].tolist() == [3.5, 3.5] and f["news_n_7"].tolist() == [1, 1]
    from app.ml.train import build_dataset
    from tests.conftest import synthetic_prices
    frame = synthetic_prices(n=120)[["session_date", "close", "volume"]]
    frame["session_date"] = pd.to_datetime(frame["session_date"]).astype("datetime64[s]")
    extra = alt.alt_features(frame["session_date"].astype("datetime64[us]"), ev, pd.DataFrame(columns=["date", "sentiment"]), macro)
    assert len(build_dataset(frame, 5, extra)) == 120


def test_volatility_target_and_baseline_same_rows():
    from app.features.technical import ML_FEATURES
    from app.ml.train import build_dataset
    from app.ml.volatility import evaluate_vol
    from tests.conftest import synthetic_prices
    frame = synthetic_prices(n=600)[["session_date", "close", "volume"]]
    extra = alt.alt_features(frame["session_date"], pd.DataFrame(columns=["date", "kind", "sentiment"]),
                             pd.DataFrame(columns=["date", "sentiment"]), pd.DataFrame(columns=["series", "obs_date", "value"]))
    ds = build_dataset(frame, 5, extra)
    a = evaluate_vol(ds, 5)
    b = evaluate_vol(ds, 5, features=ML_FEATURES + alt.ALT_FEATURES)
    assert a["n_obs"] == b["n_obs"] and a["rmse_baseline"] == b["rmse_baseline"] and np.isfinite(a["skill"])


def test_volatility_hist_baseline_uses_only_past():
    from app.ml.volatility import add_vol_target
    close = pd.Series(100 * np.exp(np.cumsum(np.r_[np.zeros(80), np.full(20, 0.01)])))
    ds = pd.DataFrame({"close": close, "vol_20": 0.0})
    d = add_vol_target(ds, 5, "hist")
    assert d["vol_baseline"].iloc[:64].isna().all()         # 60 amplitudes passées nécessaires (5 + 60 - 1)
    assert d["vol_baseline"].iloc[79] == 0.0                # tout le passé est plat
    with pytest.raises(ValueError):
        add_vol_target(ds, 5, "autre")


def test_focus_features_available_next_day_and_ignore_macro_docs():
    from app.features.alternative import focus_features
    sessions = pd.Series(pd.to_datetime(["2024-05-02", "2024-05-03", "2024-05-10", "2024-05-20"]))
    docs = pd.DataFrame({"date": pd.to_datetime(["2024-05-02", "2024-05-02", "2024-05-01"]),
                         "doc_type": ["convocations_ag", "bceao_taux_directeurs", "notations"]})
    f = focus_features(sessions, docs)
    assert f["ag_n_7"].tolist() == [0.0, 1.0, 0.0, 0.0]          # pas visible le jour même, sorti de la fenêtre à J+8
    assert f["doc_n_7"].tolist() == [1.0, 2.0, 0.0, 0.0]         # doc de la BCEAO exclu ; notations du 01/05 visible dès le 02/05
    assert f["days_since_event"].iloc[1] == 0.0          # compté depuis la date de disponibilité (J+1)
