import numpy as np
import pandas as pd

from scripts.corriger_donnees import detecter_coquilles, detecter_splits


class _DB:
    def execute(self, *a):
        return type("R", (), {"all": lambda s: []})()


def _df():
    d = pd.date_range("2020-01-01", periods=60, freq="B")
    c = np.full(60, 100.0)
    c[20] = 1000          # coquille d'une séance
    c[40:] = 10           # vrai fractionnement 10 pour 1
    return pd.DataFrame(dict(id=range(60), ticker="X", date=[x.date() for x in d], close=c, volume=1, source="s"))


def test_coquille_et_split_distingues():
    df = _df()
    q = detecter_coquilles(df)
    assert list(q["id"]) == [20] and q["facteur"].iloc[0] == 10
    s = detecter_splits(_DB(), df)
    assert len(s) == 1 and s["rapport"].iloc[0] == 10 and s["sens"].iloc[0] == "fractionnement"


def test_coquille_de_deux_jours_et_volatilite_reelle():
    d = pd.date_range("2020-01-01", periods=40, freq="B")
    c = np.full(40, 100.0)
    c[10:12] = 50.0                    # deux séances fantômes de suite, retour exact
    c[25] = 125.0
    c[26:] = 115.0                     # hausse réelle (ne revient pas) : ne doit pas être signalée
    df = pd.DataFrame(dict(id=range(40), ticker="Y", date=[x.date() for x in d], close=c, volume=1, source="s"))
    assert list(detecter_coquilles(df)["id"]) == [10, 11]
