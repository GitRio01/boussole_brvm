import numpy as np
import pandas as pd
import pytest

from app.ml.signaux import _espacer, comptes, evenements, indicateurs, tendance, verdict, verdict_groupe


def test_croisements_et_espacement():
    # cours qui chute puis rebondit : RSI sort de la survente, MACD croise à la hausse
    c = pd.Series(list(np.linspace(100, 60, 60)) + list(np.linspace(60, 90, 40)))
    ev = evenements(indicateurs(c))
    assert ev["rsi_sortie_survente"].sum() >= 1 and ev["macd_haussier"].sum() >= 1 and ev["croix_de_la_mort"].sum() == 0
    assert list(_espacer(np.array([3, 5, 14, 15, 30]))) == [3, 14, 30]


def test_comptes_succes_et_base():
    close = np.concatenate([np.full(30, 100.0), np.linspace(100, 130, 70)])     # monte toujours après la séance 30
    evt = pd.Series(False, index=range(100)); evt[[10, 35, 50]] = True
    c = comptes(close, evt, "haussier", h=20)
    assert c["n"] == 3 and c["k"] >= 2 and 0 < c["base"] < 1
    assert comptes(close, evt, "baissier", h=20)["k"] == 0


def test_verdict_niveaux():
    assert verdict(5, 5, 0.5)["niveau"] == "insuffisant"                    # trop peu de cas
    assert verdict(100, 70, 0.5)["niveau"] == "significatif"
    assert verdict(100, 50, 0.5)["niveau"] == "non démontré"
    assert verdict(100, 30, 0.5)["niveau"] == "contraire"
    g = verdict_groupe([dict(n=60, k=40, base=0.5, rend_median=0.02), dict(n=60, k=39, base=0.5, rend_median=0.01)])
    assert g["n"] == 120 and g["niveau"] == "significatif" and g["rend_median"] is not None
    assert verdict_groupe([])["niveau"] == "insuffisant"


def test_marche_aleatoire_sans_signal_significatif():
    rng = np.random.default_rng(3)
    parts = {}
    for _ in range(8):
        c = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0, 0.015, 2500))))
        ind = indicateurs(c); ev = evenements(ind)
        for sid, e in ev.items():
            parts.setdefault(sid, []).append(comptes(c.to_numpy(), e, "haussier" if sid in ("rsi_sortie_survente", "macd_haussier", "bollinger_rebond", "mm50_franchie_hausse", "croix_doree") else "baissier"))
    niveaux = [verdict_groupe(p)["niveau"] for p in parts.values()]
    assert niveaux.count("significatif") <= 1                                # pas de faux « signal fiable » sur du bruit


def test_tendance():
    c = pd.Series(np.linspace(50, 150, 300))
    assert tendance(indicateurs(c))["etat"] == "haussière"
    assert tendance(indicateurs(c[::-1].reset_index(drop=True)))["etat"] == "baissière"
    assert tendance(indicateurs(pd.Series(np.linspace(50, 80, 100))))["etat"] == "indéterminée"
