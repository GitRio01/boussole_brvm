"""Rejeu du passé d'un plan d'investissement : en une fois ou progressif (par mois / par an), dividendes réinvestis ou non.

On rejoue ce qu'aurait donné un portefeuille sur les cours réels (ajustés des fractionnements), avec :
  * le budget réparti entre les titres selon les poids choisis ; en mode progressif, le budget total est découpé en versements
    égaux (un par mois ou un par an sur la durée) ; chaque versement achète des titres ENTIERS au cours du jour, frais compris ;
  * les dividendes : le dividende de l'exercice Y est supposé payé le `jour_paiement` du `mois_paiement` de l'année Y+1 (la base ne
    contient que le montant par exercice, pas la date de détachement) ; il est net d'une retenue éventuelle ; réinvesti = racheté
    en titres du même émetteur au cours du jour de paiement (frais d'achat compris), sinon conservé en espèces sans intérêt ;
  * un dividende dont le rendement sur le cours ajusté dépasse `RENDEMENT_MAX` est écarté (probable opération sur titres non
    ajustée dans le montant) et signalé : mieux vaut ne pas compter un dividende que gonfler le résultat.
Aucune direction du marché n'est supposée : c'est un calcul sur l'historique, pas une prévision.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import brentq

RENDEMENT_MAX = 0.30
PLANS = ("unique", "mensuel", "annuel")


def dates_versements(index: pd.DatetimeIndex, debut: pd.Timestamp, annees: int, plan: str) -> list[pd.Timestamp]:
    """Séances de versement : la 1re séance de chaque mois (ou de chaque année anniversaire) depuis `debut`, sur `annees` ans."""
    idx = index[index >= debut]
    if len(idx) == 0:
        return []
    if plan == "unique":
        return [idx[0]]
    fin = debut + pd.DateOffset(years=annees)
    pas = pd.DateOffset(months=1) if plan == "mensuel" else pd.DateOffset(years=1)
    out, k = [], 0
    while True:
        cible = debut + (pas * k if k else pd.Timedelta(0))
        if cible >= fin:
            break
        i = idx.searchsorted(cible)
        if i >= len(idx):
            break
        if not out or idx[i] != out[-1]:
            out.append(idx[i])
        k += 1
    return out


def evenements_dividendes(divs: dict[int, float], index: pd.DatetimeIndex, mois: int = 6, jour: int = 30,
                          dates: dict[int, date] | None = None) -> list[tuple[pd.Timestamp, float, int]]:
    """[(séance de paiement, dividende par action, exercice)] : date réelle de paiement si `dates` la donne pour l'exercice, sinon
    paiement estimé en `mois` de l'année suivant l'exercice."""
    out = []
    for annee, montant in sorted(divs.items()):
        if not montant or montant <= 0:
            continue
        pay = pd.Timestamp((dates or {}).get(annee) or date(annee + 1, mois, min(jour, 28 if mois == 2 else 30)))
        i = index.searchsorted(pay)
        if i < len(index):                       # paiement dans la période couverte par les cours
            out.append((index[i], float(montant), annee))
    return out


def _xirr(flux: list[tuple[pd.Timestamp, float]]) -> float | None:
    if len(flux) < 2 or not any(f < 0 for _, f in flux) or not any(f > 0 for _, f in flux):
        return None
    t0 = flux[0][0]
    f = lambda r: sum(m / (1 + r) ** ((d - t0).days / 365.25) for d, m in flux)   # noqa: E731
    try:
        return float(brentq(f, -0.95, 10.0))
    except ValueError:
        return None


def rejouer(prix: pd.DataFrame, poids: dict[str, float], budget: float, plan: str, annees: int, frais: float,
            dividendes: dict[str, dict[int, float]] | None = None, reinvestir: bool = False, retenue_pct: float = 0.0,
            mois_paiement: int = 6, dates_paiement: dict[str, dict[int, date]] | None = None) -> dict:
    """`prix` : cours ajustés, index = séances (croissant), une colonne par titre, sans trou. `poids` : parts du budget (somme 1).
    Retourne les indicateurs et la courbe (valeur totale / sommes versées) ; `ecartes` liste les dividendes écartés."""
    if plan not in PLANS:
        raise ValueError(f"plan : {', '.join(PLANS)}")
    if prix.empty or budget <= 0:
        raise ValueError("Aucun cours ou budget nul.")
    debut = prix.index[-1] - pd.DateOffset(years=annees)
    debut = max(debut, prix.index[0])
    versements = dates_versements(prix.index, debut, annees, plan)
    if not versements:
        raise ValueError("Pas de séance de versement dans la période.")
    part = budget / len(versements)
    net = 1 - retenue_pct / 100
    cols = list(poids)
    actions = {t: 0 for t in cols}
    reste = {t: 0.0 for t in cols}                 # espèces non investies (arrondis, dividendes) par titre
    especes_div = 0.0                               # dividendes encaissés et non réinvestis
    flux, ecartes, recus, reinvestis, sorties = [], [], 0.0, 0.0, 0.0
    verse = set(versements)
    evts: dict[pd.Timestamp, list[tuple[str, float, int]]] = {}
    for t in cols:
        for d, montant, annee in evenements_dividendes((dividendes or {}).get(t, {}), prix.index, mois_paiement, dates=(dates_paiement or {}).get(t)):
            if d < debut:
                continue
            cours = float(prix.at[d, t])
            if cours > 0 and montant / cours > RENDEMENT_MAX:
                ecartes.append({"ticker": t, "exercice": annee, "montant": montant, "rendement_pct": montant / cours * 100})
                continue
            evts.setdefault(d, []).append((t, montant, annee))

    def acheter(t: str, cours: float) -> None:
        n = math.floor(reste[t] / (cours * (1 + frais)))
        if n > 0:
            actions[t] += n
            reste[t] -= n * cours * (1 + frais)

    dates, total, verse_cum, titres_val = [], [], [], []
    cumul = 0.0
    sub = prix.loc[debut:]
    for d, ligne in sub.iterrows():
        if d in verse:
            for t in cols:
                reste[t] += part * poids[t]
                acheter(t, float(ligne[t]))
            cumul += part
            flux.append((d, -part))
        for t, montant, _ in evts.get(d, []):
            brut = actions[t] * montant
            if brut <= 0:
                continue
            recus += brut * net
            if reinvestir:
                reste[t] += brut * net
                avant = actions[t]
                acheter(t, float(ligne[t]))
                reinvestis += (actions[t] - avant) * float(ligne[t])
            else:
                especes_div += brut * net
        vt = sum(actions[t] * float(ligne[t]) for t in cols)
        dates.append(d)
        titres_val.append(vt)
        total.append(vt + especes_div + sum(reste.values()))
        verse_cum.append(cumul)
    dernier = sub.iloc[-1]
    val_titres = sum(actions[t] * float(dernier[t]) for t in cols)
    net_vente = val_titres * (1 - frais) + especes_div + sum(reste.values())
    flux.append((sub.index[-1], net_vente))
    investi = cumul
    pas = max(1, len(dates) // 300)
    ix = sorted(set(range(0, len(dates), pas)) | {len(dates) - 1})
    return {
        "plan": plan, "reinvestir": bool(reinvestir), "debut": sub.index[0].date().isoformat(), "fin": sub.index[-1].date().isoformat(),
        "nb_versements": len(versements), "versement": part, "investi": investi, "valeur_titres": val_titres,
        "especes": especes_div + sum(reste.values()), "valeur_finale": val_titres + especes_div + sum(reste.values()),
        "net_apres_vente": net_vente, "gain_pct": (net_vente / investi - 1) * 100 if investi else None,
        "tri_pct": (lambda r: None if r is None else r * 100)(_xirr(flux)),
        "dividendes_recus": recus, "dividendes_reinvestis": reinvestis, "ecartes": ecartes,
        "titres": {t: int(actions[t]) for t in cols},
        "courbe": [{"date": dates[i].date().isoformat(), "valeur": float(total[i]), "verse": float(verse_cum[i])} for i in ix],
    }
