import numpy as np
import pandas as pd

from app.features.technical import ML_FEATURES, add_technical_indicators
from app.nlp.sentiment import score_sentiment
from tests.conftest import synthetic_prices


def test_indicators_are_computed_per_ticker():
    a = synthetic_prices(120, "A", seed=1)
    b = synthetic_prices(120, "B", seed=2)
    b["close"] *= 50
    both = add_technical_indicators(pd.concat([a, b]))
    alone = add_technical_indicators(a)
    got = both[both.ticker == "A"]["sma_20"].to_numpy()
    assert np.allclose(got, alone["sma_20"].to_numpy(), equal_nan=True)   # B ne contamine pas A
    assert np.isnan(both[both.ticker == "B"]["sma_20"].iloc[:19]).all()   # pas de valeur avant 20 séances


def test_no_lookahead():
    df = synthetic_prices(150)
    full = add_technical_indicators(df)
    cut = add_technical_indicators(df.iloc[:100])
    for col in ML_FEATURES:                # tronquer le futur ne change pas le passé
        assert np.allclose(full[col].iloc[:100], cut[col], equal_nan=True), col


def test_rsi_bounds_and_scale_free_features():
    out = add_technical_indicators(synthetic_prices(300))
    assert out["rsi_14"].dropna().between(0, 100).all()
    assert out["bb_pctb"].dropna().abs().max() < 5


def test_sentiment_lexicon_and_negation():
    assert score_sentiment("Le bénéfice progresse, dividende en hausse") > 0
    assert score_sentiment("Crise, pénurie et perte") < 0
    assert score_sentiment("pas de hausse") < 0           # négation inverse la polarité
    assert score_sentiment("") == 0.0 and -1 <= score_sentiment("hausse " * 50) <= 1
