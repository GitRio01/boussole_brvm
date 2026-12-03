"""Lectures statistiques descriptives d'un titre : zones du canal et volatilité, saisonnalité, probabilités historiques,
valorisation par le PER, niveaux repérés.

Tout est DESCRIPTIF : on compte ce qui s'est passé. Aucune fonction ne produit d'ordre, de stop, d'objectif ou de
recommandation. Les fenêtres de rendement se chevauchent (une observation par séance) : on donne donc aussi le nombre
de cas indépendants (≈ n / horizon), seul à même de dire si un pourcentage repose sur quelque chose.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

JOURS_AN = 365.25
SEANCES_AN = 250
BORNES = (-2.0, -1.0, 0.0, 1.0, 2.0)
ZONES = ("< −2σ", "−2σ à −1σ", "−1σ à 0", "0 à +1σ", "+1σ à +2σ", "> +2σ")
NORMALE = (2.3, 13.6, 34.1, 34.1, 13.6, 2.3)       # % attendus si les écarts suivaient une loi normale
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
HORIZONS_PROBA = ((20, "1 mois"), (60, "3 mois"), (125, "6 mois"))
MIN_SEANCES = 750


def _f(x, d=4):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), d)


def zone_de(z: float) -> int:
    return int(np.searchsorted(BORNES, z, side="right"))


def ecarts_canal(dates, valeurs) -> tuple[np.ndarray, float, float, float]:
    """(z par séance, σ, pente, ordonnée) : écart à la droite de régression de ln(cours), en σ résiduels."""
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    y = np.log(np.asarray(valeurs, float))
    t = (d - d[0]).days.to_numpy() / JOURS_AN
    b, a = np.polyfit(t, y, 1)
    res = y - (a + b * t)
    sigma = float(np.sqrt(res @ res / max(len(y) - 2, 1)))
    return res / sigma, sigma, float(b), float(a)


def _moments(x: np.ndarray) -> tuple[float, float, float | None]:
    """(asymétrie, kurtosis en excès, p de Jarque-Bera ; p petit = écarts non normaux)."""
    n = len(x)
    m = x - x.mean()
    s2 = float((m ** 2).mean())
    if n < 8 or s2 <= 0:
        return 0.0, 0.0, None
    sk = float((m ** 3).mean() / s2 ** 1.5)
    ku = float((m ** 4).mean() / s2 ** 2 - 3)
    jb = n / 6 * (sk ** 2 + ku ** 2 / 4)
    return sk, ku, math.exp(-jb / 2)          # chi² à 2 degrés de liberté : P(X>jb) = exp(-jb/2)


def zones_volatilite(dates, valeurs) -> dict:
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    v = np.asarray(valeurs, float)
    z, sigma, _, _ = ecarts_canal(d, v)
    lr = np.diff(np.log(v))
    zi = np.array([zone_de(x) for x in z])
    n = len(z)
    zones = []
    for k, nom in enumerate(ZONES):
        idx = np.where(zi[1:] == k)[0]          # rendement du jour rattaché à la zone du jour
        zones.append({"zone": nom, "n": int((zi == k).sum()), "part": _f((zi == k).mean() * 100, 1), "normale": NORMALE[k],
                      "vol_quotidienne": _f(lr[idx].std() * 100, 2) if len(idx) > 5 else None})
    sk, ku, p_jb = _moments(z)
    phi = float(np.corrcoef(z[:-1], z[1:])[0, 1]) if n > 10 else float("nan")
    demi_vie = (math.log(0.5) / math.log(phi)) if 0 < phi < 1 else None
    signe = np.sign(z)
    croisements = int((signe[1:] * signe[:-1] < 0).sum())
    annees = []
    for an in sorted(set(d.year)):
        m = d.year == an
        idx = np.where(m)[0]
        if len(idx) < 20:
            continue
        r = lr[[i - 1 for i in idx if i > 0]]
        annees.append({"annee": int(an), "seances": int(m.sum()), "vol_annuelle": _f(r.std() * math.sqrt(SEANCES_AN) * 100, 0),
                       "z_moyen": _f(z[m].mean(), 2), "jours_hors_2s": int((np.abs(z[m]) > 2).sum())})
    return {
        "sigma_pct": _f((math.exp(sigma) - 1) * 100, 1), "z_actuel": _f(z[-1], 2), "zone_actuelle": ZONES[zone_de(z[-1])],
        "zones": zones, "asymetrie": _f(sk, 2), "kurtosis_exces": _f(ku, 2), "p_jarque_bera": _f(p_jb, 4),
        "part_hors_2s": _f((np.abs(z) > 2).mean() * 100, 1), "part_hors_2s_normale": 4.6,
        "part_au_dessus_droite": _f((z > 0).mean() * 100, 1), "croisements_droite": croisements,
        "autocorrelation": _f(phi, 3), "demi_vie_seances": _f(demi_vie, 0),
        "part_seances_sans_variation": _f((lr == 0).mean() * 100, 1),
        "vol_20": _f(lr[-20:].std() * math.sqrt(SEANCES_AN) * 100, 0), "vol_60": _f(lr[-60:].std() * math.sqrt(SEANCES_AN) * 100, 0),
        "vol_historique": _f(lr.std() * math.sqrt(SEANCES_AN) * 100, 0), "par_annee": annees,
    }


def saisonnalite(dates, valeurs) -> dict:
    s = pd.Series(np.asarray(valeurs, float), index=pd.DatetimeIndex(pd.to_datetime(dates)))
    fin = s.groupby([s.index.year, s.index.month]).last()
    mois_en_cours = (s.index[-1].year, s.index[-1].month)
    rend = (fin / fin.shift(1) - 1).dropna() * 100
    rend = rend[[i != mois_en_cours for i in rend.index]]             # un mois non terminé n'est pas une observation
    lignes = []
    for m in range(1, 13):
        r = rend[[i[1] == m for i in rend.index]]
        if len(r) == 0:
            continue
        ans = [i[0] for i in r.index]
        v = r.to_numpy()
        sans = np.sort(v)[1:-1] if len(v) > 2 else v
        moy, moy_sans = float(v.mean()), float(sans.mean())
        lignes.append({
            "mois": m, "nom": MOIS[m - 1], "n": len(v), "moyenne": _f(moy, 1), "mediane": _f(np.median(v), 1),
            "part_hausse": _f((v > 0).mean() * 100, 0), "pire": _f(v.min(), 1), "pire_annee": ans[int(v.argmin())],
            "meilleur": _f(v.max(), 1), "meilleur_annee": ans[int(v.argmax())], "moyenne_sans_extremes": _f(moy_sans, 1),
            "fragile": bool(len(v) < 8 or np.sign(moy) != np.sign(moy_sans) or abs(moy_sans) < abs(moy) / 2)})
    return {"mois": lignes, "n_mois": int(len(rend)),
            "avertissement": "Une moyenne mensuelle repose sur une observation par année : quelques années seulement. « Fragile » = peu d'années, "
                             "ou une seule année extrême fait la moyenne. Une saisonnalité n'est pas démontrée par un tel tableau."}


def probabilites(dates, valeurs) -> dict:
    v = np.asarray(valeurs, float)
    z, _, _, _ = ecarts_canal(dates, v)
    zi = np.array([zone_de(x) for x in z])
    zc = int(zi[-1])
    res = []
    for h, nom in HORIZONS_PROBA:
        if len(v) <= h + 20:
            continue
        r = (v[h:] / v[:-h] - 1) * 100
        z0 = zi[:-h]

        def stats(x):
            if len(x) == 0:
                return None
            return {"n": int(len(x)), "n_indep": int(len(x) // h), "p_hausse": _f((x > 0).mean() * 100, 0), "p_plus10": _f((x > 10).mean() * 100, 0),
                    "p_moins10": _f((x < -10).mean() * 100, 0), "mediane": _f(np.median(x), 1),
                    "p10": _f(np.percentile(x, 10), 1), "p90": _f(np.percentile(x, 90), 1)}
        res.append({"h": h, "nom": nom, "toutes": stats(r), "zone_actuelle": stats(r[z0 == zc]),
                    "par_zone": [{"zone": ZONES[k], **(stats(r[z0 == k]) or {"n": 0, "n_indep": 0, "p_hausse": None})} for k in range(6)]})
    return {"zone_actuelle": ZONES[zc], "horizons": res,
            "avertissement": "Fréquences observées sur l'historique de ce titre, avec des fenêtres qui se chevauchent : les « cas indépendants » (≈ n / horizon) "
                             "disent le poids réel de chaque pourcentage. Moins d'une dizaine de cas = aucun enseignement."}


def niveaux(dates, valeurs) -> dict:
    v = np.asarray(valeurs, float)
    z, sigma, b, a = ecarts_canal(dates, v)
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    t = (d - d[0]).days.to_numpy()[-1] / JOURS_AN
    c = a + b * t
    px = float(v[-1])

    def n(nom, val, type_):
        return {"nom": nom, "type": type_, "valeur": _f(val, 2), "ecart_pct": _f((val / px - 1) * 100, 1)}
    out = []
    for h, lab in ((20, "20 séances"), (60, "60 séances"), (250, "52 semaines")):
        w = v[-h:]
        out += [n(f"Plus haut de clôture, {lab}", w.max(), "haut"), n(f"Plus bas de clôture, {lab}", w.min(), "bas")]
    for k in (2, 1):
        out.append(n(f"Canal +{k}σ", math.exp(c + k * sigma), "canal"))
    out.append(n("Droite de tendance", math.exp(c), "canal"))
    for k in (1, 2):
        out.append(n(f"Canal −{k}σ", math.exp(c - k * sigma), "canal"))
    out.sort(key=lambda x: -x["valeur"])
    return {"cours": _f(px, 2), "date": str(d[-1].date()), "niveaux": out,
            "note": "Repères tirés de l'historique des clôtures (pas des plus hauts/bas en séance). Ils situent le cours ; ils ne constituent ni un ordre, ni un stop, ni un objectif."}


def valorisation_per(dates_brutes, cours_bruts, eps_par_annee: dict[int, float], derniere_scission=None, decalage_publication_mois=6) -> dict:
    """PER historique = cours / BNPA du dernier exercice supposé publié (exercice N connu à partir de juillet N+1 : hypothèse
    prudente, évite d'utiliser un chiffre pas encore public). Cours NON ajustés : le BNPA est dans l'échelle de l'époque."""
    s = pd.Series(np.asarray(cours_bruts, float), index=pd.DatetimeIndex(pd.to_datetime(dates_brutes)))
    if derniere_scission is not None:
        s = s[s.index > pd.Timestamp(derniere_scission)]            # avant une scission, BNPA et cours ne sont pas dans la même échelle
    eps = {a: e for a, e in eps_par_annee.items() if e is not None}
    if not eps or len(s) < 60:
        return {"disponible": False, "raison": "BNPA ou historique insuffisant."}
    annees = sorted(eps)
    per, bnpa_utilise = [], []
    for ts, px in s.items():
        dispo = [a for a in annees if pd.Timestamp(year=a + 1, month=1, day=1) + pd.DateOffset(months=decalage_publication_mois) <= ts]
        e = eps[dispo[-1]] if dispo else None
        bnpa_utilise.append(dispo[-1] if dispo else None)
        per.append(px / e if e and e > 0 else np.nan)
    p = pd.Series(per, index=s.index)
    valides = p[(p > 0) & (p <= 60)]
    if len(valides) < 120:
        return {"disponible": False, "raison": "Moins de 120 séances avec un PER exploitable (BNPA positif et PER ≤ 60)."}
    dernier_an = annees[-1]
    e_act = eps[dernier_an]
    per_act = float(s.iloc[-1] / e_act) if e_act and e_act > 0 else None
    q1, med, q3 = (float(valides.quantile(x)) for x in (0.25, 0.5, 0.75))
    rang = float((valides < per_act).mean() * 100) if per_act else None
    ann = []
    for an in sorted(set(valides.index.year)):
        x = valides[valides.index.year == an]
        if len(x) >= 20:
            ann.append({"annee": int(an), "per_median": _f(x.median(), 1), "seances": int(len(x))})
    ref = {k: _f(q * e_act, 0) for k, q in (("q1", q1), ("mediane", med), ("q3", q3))} if e_act and e_act > 0 else None
    # décomposition du chemin du cours entre le début et la fin de la période valorisable
    deb = valides.index[0]
    e0 = eps[bnpa_utilise[list(s.index).index(deb)]]
    deco = None
    if e0 and e0 > 0 and per_act:
        deco = {"debut": str(deb.date()), "cours_debut": _f(s.loc[deb], 0), "cours_fin": _f(s.iloc[-1], 0), "bnpa_debut": _f(e0, 1), "bnpa_fin": _f(e_act, 1),
                "variation_bnpa_pct": _f((e_act / e0 - 1) * 100, 0), "per_debut": _f(valides.iloc[0], 1), "per_fin": _f(per_act, 1),
                "variation_per_pct": _f((per_act / valides.iloc[0] - 1) * 100, 0), "variation_cours_pct": _f((s.iloc[-1] / s.loc[deb] - 1) * 100, 0)}
    return {"disponible": True, "exercice": dernier_an, "bnpa": _f(e_act, 1), "per_actuel": _f(per_act, 1),
            "per_q1": _f(q1, 1), "per_median": _f(med, 1), "per_q3": _f(q3, 1), "rang_pct": _f(rang, 0),
            "couverture_pct": _f(len(valides) / len(s) * 100, 0), "depuis": str(s.index[0].date()),
            "cours_equivalents": ref, "par_annee": ann, "decomposition": deco,
            "note": ("PER = cours ÷ BNPA du dernier exercice publié (supposé connu en juillet de l'année suivante), cours non ajustés. Les PER > 60 ou à BNPA ≤ 0 "
                     "sont écartés. « Cours équivalent » = BNPA actuel × PER historique : une lecture de l'écart de valorisation, pas un objectif.")}
