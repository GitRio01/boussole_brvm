import numpy as np
import pandas as pd

from app.ml import event_study as es


def _closes(n=400, seed=0, tickers=("A", "B", "C", "D")):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2020-01-01", periods=n)
    return {t: pd.DataFrame({"session_date": d, "close": 100 * np.exp(np.cumsum(rng.normal(0, .01, n)))}) for t in tickers}


def test_planted_jump_is_detected_and_placebo_is_calm():
    c = _closes()
    d = pd.to_datetime(c["A"]["session_date"]).reset_index(drop=True)
    ev = []
    for k in (100, 160, 220, 280):                      # 4 sauts de +8 % sur A à J0
        c["A"].loc[k:, "close"] *= 1.08
        ev.append(("A", d[k], "avis"))
    ar = es.abnormal_returns(c)
    events = pd.DataFrame(ev, columns=["ticker", "date", "doc_type"])
    m = es.measure(ar, events)
    assert len(m) == 4 and m["car_0_1"].mean() > 0.05 and abs(m["car_m5_m1"].mean()) < 0.03
    s = es.summarize(m, es.placebo(ar, events, n_draws=100))
    assert s["car_0_1"] > 0.05 and s["car_0_1_p"] < 0.05


def test_edge_events_are_skipped():
    c = _closes()
    ar = es.abnormal_returns(c)
    d = pd.to_datetime(c["A"]["session_date"]).reset_index(drop=True)
    assert es.event_metrics(ar, "A", d[10]) is None          # pas assez d'historique avant
    assert es.event_metrics(ar, "A", d.iloc[-2]) is None          # pas assez après
    assert es.event_metrics(ar, "ZZ", d[200]) is None        # titre inconnu


def test_placebo_matching_keeps_same_year():
    c = _closes(n=700)
    ar = es.abnormal_returns(c)
    d = pd.to_datetime(c["A"]["session_date"]).reset_index(drop=True)
    events = pd.DataFrame([("A", d[200], "avis"), ("B", d[500], "avis")], columns=["ticker", "date", "doc_type"])
    for match in ("annee", "mois", "aucun"):
        assert len(es.placebo(ar, events, n_draws=5, match=match)) == 5


def test_raw_returns_for_index_keeps_signal_that_market_adjustment_would_erase():
    c = _closes(tickers=("IDX",))
    d = pd.to_datetime(c["IDX"]["session_date"]).reset_index(drop=True)
    c["IDX"].loc[150:, "close"] *= 1.05
    assert es.abnormal_returns(c)["IDX"].abs().max() == 0            # seul titre = marché : tout s'annule
    ar = es.abnormal_returns(c, market_adjust=False)
    m = es.event_metrics(ar, "IDX", d[150])
    assert m["car_0_1"] > 0.03


def test_event_days_split_families():
    from scripts.event_study_index import event_days
    docs = pd.DataFrame({"date": pd.to_datetime(["2024-05-02", "2024-05-02", "2024-05-03", "2024-06-01"]),
                         "doc_type": ["convocations_ag", "notations", "bceao_taux_directeurs", "bulletin_mensuel"]})
    f = event_days(docs)
    assert len(f["societes"]) == 1 and len(f["ag"]) == 1 and len(f["taux_bceao"]) == 1
