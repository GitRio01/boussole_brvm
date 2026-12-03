import numpy as np
import pandas as pd
import pytest

from app.ml.plan import dates_versements, evenements_dividendes, rejouer


def prix(n=1300, tendance=0.0, debut="2020-01-02"):
    idx = pd.bdate_range(debut, periods=n)
    return pd.DataFrame({"AAA": 1000 * np.exp(tendance * np.arange(n))}, index=idx)


def test_dates_de_versement():
    p = prix(1300)
    assert len(dates_versements(p.index, p.index[0], 3, "unique")) == 1
    m = dates_versements(p.index, p.index[0], 3, "mensuel")
    assert len(m) == 36 and m[0] == p.index[0] and all(b > a for a, b in zip(m, m[1:]))
    a = dates_versements(p.index, p.index[0], 3, "annuel")
    assert len(a) == 3 and (a[1] - a[0]).days >= 360


def test_cours_constant_sans_frais_ni_dividende_rend_zero():
    r = rejouer(prix(800), {"AAA": 1.0}, 1_000_000, "mensuel", 2, frais=0.0)
    assert r["gain_pct"] == pytest.approx(0.0, abs=0.2) and r["nb_versements"] == 24 and r["tri_pct"] == pytest.approx(0.0, abs=0.5)


def test_frais_creusent_le_resultat():
    r = rejouer(prix(800), {"AAA": 1.0}, 1_000_000, "unique", 2, frais=0.01)
    assert r["gain_pct"] < -1.5       # 1 % à l'achat + 1 % à la vente


def test_reinvestir_bat_encaisser_quand_le_cours_monte():
    p = prix(1400, tendance=0.0006)
    div = {"AAA": {2020: 50.0, 2021: 50.0, 2022: 50.0}}
    r1 = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 4, 0.0, div, reinvestir=True)
    r0 = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 4, 0.0, div, reinvestir=False)
    assert r1["dividendes_recus"] > 0 and r1["dividendes_reinvestis"] > 0 and r0["dividendes_reinvestis"] == 0
    assert r1["valeur_finale"] > r0["valeur_finale"] > 1_000_000 * 0.9


def test_retenue_reduit_les_dividendes_et_dividende_aberrant_ecarte():
    p = prix(1400)
    d = {"AAA": {2020: 100.0}}
    brut = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 4, 0.0, d, retenue_pct=0)
    net = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 4, 0.0, d, retenue_pct=10)
    assert net["dividendes_recus"] == pytest.approx(brut["dividendes_recus"] * 0.9)
    aberrant = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 4, 0.0, {"AAA": {2020: 5000.0}})
    assert aberrant["dividendes_recus"] == 0 and aberrant["ecartes"][0]["exercice"] == 2020


def test_progressif_achete_moins_cher_quand_le_cours_baisse_puis_remonte():
    n = 800
    idx = pd.bdate_range("2020-01-02", periods=n)
    v = np.concatenate([np.linspace(1000, 500, n // 2), np.linspace(500, 1000, n - n // 2)])
    p = pd.DataFrame({"AAA": v}, index=idx)
    unique = rejouer(p, {"AAA": 1.0}, 1_000_000, "unique", 3, 0.0)
    progressif = rejouer(p, {"AAA": 1.0}, 1_000_000, "mensuel", 3, 0.0)
    assert progressif["gain_pct"] > unique["gain_pct"]


def test_paiement_estime_en_juin_de_l_annee_suivante():
    idx = pd.bdate_range("2020-01-02", periods=1500)
    ev = evenements_dividendes({2021: 10.0}, idx)
    assert ev[0][0].year == 2022 and ev[0][0].month == 6


def test_date_reelle_de_paiement_prime_sur_l_estimation():
    from datetime import date
    idx = pd.bdate_range("2020-01-02", periods=1500)
    ev = evenements_dividendes({2021: 10.0}, idx, dates={2021: date(2022, 4, 20)})
    assert ev[0][0] == pd.Timestamp("2022-04-20")
