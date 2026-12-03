import numpy as np
import pandas as pd
import pytest

from app.ml import analyse as A


def serie(n=1600, seed=3, pente=0.1, bruit=0.012):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2017-01-02", periods=n)
    t = (d - d[0]).days.to_numpy() / 365.25
    return d, 100 * np.exp(pente * t + np.cumsum(rng.normal(0, bruit, n)) * 0.3 + rng.normal(0, 0.02, n))


def test_zones_somment_a_100_et_zone_actuelle():
    d, v = serie()
    r = A.zones_volatilite(d, v)
    assert sum(z["n"] for z in r["zones"]) == len(v)
    assert r["zone_actuelle"] in A.ZONES and r["zones"][0]["normale"] == 2.3
    assert 0 <= r["part_hors_2s"] <= 100 and r["vol_20"] is not None


def test_saisonnalite_exclut_le_mois_en_cours_et_signale_la_fragilite():
    d, v = serie()
    r = A.saisonnalite(d, v)
    assert len(r["mois"]) == 12 and all(m["n"] >= 5 for m in r["mois"])
    assert r["n_mois"] <= len(set(zip(d.year, d.month))) - 1
    assert all(isinstance(m["fragile"], bool) for m in r["mois"])


def test_probabilites_comptent_les_cas_independants():
    d, v = serie()
    r = A.probabilites(d, v)
    h60 = next(x for x in r["horizons"] if x["h"] == 60)
    assert h60["toutes"]["n"] == len(v) - 60 and h60["toutes"]["n_indep"] == (len(v) - 60) // 60
    assert 0 <= h60["toutes"]["p_hausse"] <= 100 and len(h60["par_zone"]) == 6


def test_niveaux_ecart_au_cours_et_tri():
    d, v = serie()
    r = A.niveaux(d, v)
    vals = [n["valeur"] for n in r["niveaux"]]
    assert vals == sorted(vals, reverse=True)
    haut = next(n for n in r["niveaux"] if n["nom"] == "Plus haut de clôture, 60 séances")
    assert haut["ecart_pct"] == pytest.approx((haut["valeur"] / r["cours"] - 1) * 100, abs=0.1) and haut["ecart_pct"] >= 0


def test_per_ecarte_bnpa_negatif_et_exclut_avant_scission():
    d, v = serie()
    eps = {a: 5.0 for a in range(2016, 2026)}
    r = A.valorisation_per(d, v, eps)
    assert r["disponible"] and r["per_actuel"] == pytest.approx(v[-1] / 5.0, abs=0.1)
    assert r["per_q1"] <= r["per_median"] <= r["per_q3"]
    assert not A.valorisation_per(d, v, {a: -1.0 for a in range(2016, 2026)})["disponible"]
    r2 = A.valorisation_per(d, v, eps, derniere_scission=d[-100])
    assert not r2["disponible"] or r2["depuis"] >= str(d[-100].date())
