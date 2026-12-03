import numpy as np
import pandas as pd

from app.features.market_index import INDEX_FEATURES, USER_FEATURES, add_relative, index_features
from app.ml.train import build_dataset


def _frames(n=120):
    d = pd.bdate_range("2021-01-01", periods=n)
    rng = np.random.default_rng(1)
    stock = pd.DataFrame({"session_date": d, "close": 100 * np.exp(np.cumsum(rng.normal(0, .01, n))), "volume": 10})
    idx = pd.DataFrame({"session_date": d, "close": 1000 * np.exp(np.cumsum(rng.normal(0, .005, n)))})
    return stock, idx


def test_index_features_use_only_past_and_present():
    stock, idx = _frames()
    full = index_features(stock["session_date"], idx)
    cut = index_features(stock["session_date"].iloc[:80], idx.iloc[:80])
    assert np.allclose(full[INDEX_FEATURES[:4]].iloc[:80].to_numpy(), cut[INDEX_FEATURES[:4]].to_numpy(), equal_nan=True)


def test_dataset_has_all_user_features():
    stock, idx = _frames()
    ds = add_relative(build_dataset(stock, 5, index_features(stock["session_date"], idx)))
    assert set(USER_FEATURES) <= set(ds.columns)
    row = ds.dropna(subset=["idx_ret_20", "ret_20"]).iloc[-1]
    assert abs(row["rel_ret_20"] - (row["ret_20"] - row["idx_ret_20"])) < 1e-12
