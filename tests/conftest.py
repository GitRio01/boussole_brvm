"""Fixtures de test : base SQLite temporaire (jamais la vraie base)."""
import os
import tempfile
from pathlib import Path

# DOIT être défini avant l'import de `app` (la configuration est lue à l'import).
_TMP = Path(tempfile.mkdtemp(prefix="brvm_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.sqlite3').as_posix()}"
os.environ["MODEL_DIR"] = str(_TMP / "models")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from app import database, models  # noqa: E402,F401


@pytest.fixture()
def db():
    """Base vide recréée pour chaque test."""
    database.Base.metadata.drop_all(database.engine)
    database.Base.metadata.create_all(database.engine)
    with database.SessionLocal() as session:
        yield session


def synthetic_prices(n=400, ticker="TEST.SN", seed=0, start="2023-01-02", drift=0.0003):
    """Marche aléatoire log-normale avec ~25 % de séances inchangées (comme la BRVM)."""
    rng = np.random.default_rng(seed)
    ret = rng.normal(drift, 0.015, n) * (rng.random(n) > 0.25)
    close = np.round(1000 * np.exp(np.cumsum(ret)), 0)
    dates = pd.bdate_range(start, periods=n)
    return pd.DataFrame({
        "ticker": ticker, "session_date": dates, "open": close, "high": close * 1.005,
        "low": close * 0.995, "close": close, "volume": rng.integers(0, 5000, n),
    })
