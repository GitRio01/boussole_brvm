import numpy as np
import pandas as pd
import pytest

from app.ml.canal import backtest, canal, rendement_total


def serie(n=1500, pente=0.12, bruit=0.05, rho=0.0, seed=1):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2016-01-04", periods=n)
    t = (d - d[0]).days.to_numpy() / 365.25
    eps = np.zeros(n)
    for i in range(1, n):
        eps[i] = rho * eps[i - 1] + rng.normal(0, bruit)
    return d, 100 * np.exp(pente * t + eps)


def test_canal_retrouve_la_pente_et_la_position():
    d, v = serie(pente=0.12, bruit=0.03)
    c = canal(d, v)
    assert c["pente_pct_an"] == pytest.approx(np.expm1(0.12) * 100, abs=1.5)
    assert c["r2"] > 0.8 and 0 < c["sigma"] < 0.1
    assert c["fin"]["-2"] < c["fin"]["-1"] < c["fin"]["droite"] < c["fin"]["+1"] < c["fin"]["+2"]
    assert c["futur"]["droite"] > c["fin"]["droite"] and c["futur"]["date"] > c["fin"]["date"]
    v2 = v.copy(); v2[-1] = c["fin"]["+2"] * 1.2
    assert canal(d, v2)["z"] > 2


def test_canal_refuse_peu_de_donnees():
    d, v = serie(n=30)
    with pytest.raises(ValueError):
        canal(d, v)


def test_rendement_total_reinvestit_les_dividendes():
    d = pd.bdate_range("2020-01-01", periods=10)
    tr = rendement_total(d, [100.0] * 10, [(d[5], 10.0)])      # 10 % de dividende, cours plat : +10 % de valeur
    assert tr.iloc[4] == pytest.approx(100.0) and tr.iloc[5] == pytest.approx(110.0) and tr.iloc[-1] == pytest.approx(110.0)
    assert rendement_total(d, [100.0] * 10, [(d[0], 10.0)]).iloc[-1] == pytest.approx(100.0)   # avant la 1re séance : sans effet


def test_backtest_la_droite_aide_si_le_cours_revient_vers_elle():
    d, v = serie(n=2200, pente=0.10, bruit=0.06, rho=0.97, seed=3)          # bruit persistant mais stationnaire autour de la droite
    r = backtest(d, v, horizons=(120,))[120]
    assert r["n"] > 20 and r["skill"] > 0 and r["corr_z"] < 0


def test_backtest_marche_aleatoire_pas_de_gain_et_structure():
    rng = np.random.default_rng(7)
    d = pd.bdate_range("2014-01-01", periods=2500)
    v = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.012, 2500)))
    r = backtest(d, v, horizons=(60, 250))
    assert r[60]["skill"] < 0.15 and set(r[250]) == {"n", "n_indep", "skill", "corr_z", "couv_1s", "couv_2s"}
    assert backtest(d[:100], v[:100], horizons=(60,))[60]["n"] < 8


def test_serie_canal_alignee_et_ordonnee():
    from app.ml.canal import serie_canal
    d, v = serie(n=500)
    s = serie_canal(d, v, pas=7)
    n = len(s["date"])
    assert n == len(s["valeur"]) == len(s["droite"]) == len(s["+2"]) and s["date"][-1] == d[-1].date().isoformat()
    assert all(a < b < c for a, b, c in zip(s["-1"], s["droite"], s["+1"]))


def test_cone_couverture_correcte_sur_marche_a_volatilite_variable():
    """Marche aléatoire à volatilité qui change par régimes : le cône « volatilité » doit couvrir ~80 % ; il se mesure hors échantillon."""
    from app.ml.canal import backtest_cone, cone, meilleure_methode
    rng = np.random.default_rng(3)
    n = 3000
    sig = np.repeat(rng.choice([0.004, 0.012, 0.025], size=n // 150 + 1), 150)[:n]
    v = 100 * np.exp(np.cumsum(rng.normal(0, sig)))
    d = pd.bdate_range("2010-01-04", periods=n)
    bt = backtest_cone(d, v, horizons=(20, 60))
    assert bt["volatilite"][20]["couv"] == pytest.approx(0.80, abs=0.12)
    m, couv = meilleure_methode(bt)
    assert m in bt and couv is not None
    pts = cone(d, v, (20, 60), m)
    assert len(pts) == 2 and all(p["bas"] < p["median"] < p["haut"] for p in pts) and pts[1]["date"] > pts[0]["date"]


def test_cone_refuse_sans_historique():
    from app.ml.canal import cone
    d, v = serie(n=80)
    assert cone(d, v, (60,)) == []


def test_zone_canal_parts_reste_et_depuis():
    import numpy as np, pandas as pd
    from app.ml.canal import zone_canal
    n = 800
    dates = pd.bdate_range("2020-01-01", periods=n)
    rng = np.random.default_rng(0)
    base = 100 * np.exp(0.0004 * np.arange(n) + rng.normal(0, 0.01, n))
    r = zone_canal(dates, base)
    assert r and abs(sum(r["parts"]) - 100) < 1e-6 and 0 <= r["zone"] <= 5 and r["depuis"] >= 1
    assert all(x is None or 0 <= x <= 100 for x in r["reste"])
    haut = base.copy(); haut[-1] = r["droite"] * np.exp(3 * r["sigma"])             # dernier cours à +3σ : zone 5, depuis 1 séance
    h = zone_canal(dates, haut)
    assert h["zone"] == 5 and h["depuis"] == 1
    assert zone_canal(dates[:30], base[:30]) is None
