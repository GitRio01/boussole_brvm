"""Canal de régression log-linéaire (tendance ± k σ) et test de sa valeur prédictive hors échantillon.

Le canal est une DESCRIPTION : on ajuste ln(valeur) = a + b·t sur tout l'historique, σ = écart-type des résidus, et
on lit où se trouve le dernier point (z = écart à la droite, en σ). Prolonger les droites dans le futur est un
scénario, pas une prévision, tant qu'on n'a pas montré hors échantillon que la droite prolongée bat « la valeur ne
bouge pas ». `backtest` fait ce test : à chaque origine on n'utilise QUE le passé, puis on compare à ce qui s'est passé.

Valeur = cours ajusté des fractionnements, ou « rendement total » (dividendes réinvestis) si on connaît les dates de
détachement (`rendement_total`). Sans ces dates, le canal est tracé sur le cours seul : il sous-estime la tendance
des titres qui distribuent beaucoup.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

JOURS_AN = 365.25
MIN_POINTS = 60


def rendement_total(dates, closes, dividendes) -> pd.Series:
    """Rendement total rebasé sur le premier cours : chaque dividende brut est réinvesti au cours du jour de détachement.

    `dividendes` : liste de (date_de_détachement, montant_brut_par_action), mêmes unités que `closes` (ajustées des
    fractionnements). Un détachement hors de la période ou sans cours ce jour-là prend la séance suivante.
    """
    s = pd.Series(np.asarray(closes, float), index=pd.DatetimeIndex(pd.to_datetime(dates)))
    parts = pd.Series(1.0, index=s.index)
    for d, montant in dividendes:
        if not montant or montant <= 0:
            continue
        i = s.index.searchsorted(pd.Timestamp(d))
        if 0 < i < len(s):                 # un détachement avant la 1re séance ne s'applique pas
            parts.iloc[i] *= 1 + montant / s.iloc[i]
    return s * parts.cumprod()


def _ajuste(t: np.ndarray, y: np.ndarray) -> tuple[float, float, float, float]:
    """(pente, ordonnée, σ résiduel, R²) de y = a + b·t."""
    b, a = np.polyfit(t, y, 1)
    res = y - (a + b * t)
    sigma = float(np.sqrt(res @ res / max(len(y) - 2, 1)))
    ss = float(((y - y.mean()) ** 2).sum())
    return float(b), float(a), sigma, (1 - float(res @ res) / ss) if ss > 0 else 0.0


def canal(dates, valeurs, mois_futurs: int = 12, ks=(1, 2)) -> dict:
    """Droite de régression et bandes ±kσ : au début, à la fin de l'historique et `mois_futurs` mois plus loin."""
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    v = np.asarray(valeurs, float)
    if len(v) < MIN_POINTS or (v <= 0).any():
        raise ValueError(f"Il faut au moins {MIN_POINTS} cours strictement positifs (reçu {len(v)}).")
    t = (d - d[0]).days.to_numpy() / JOURS_AN
    b, a, sigma, r2 = _ajuste(t, np.log(v))
    fin_futur = d[-1] + pd.DateOffset(months=mois_futurs)
    t_fut = (fin_futur - d[0]).days / JOURS_AN

    def niveaux(tt: float) -> dict:
        c = a + b * tt
        return {"droite": float(np.exp(c)), **{f"+{k}": float(np.exp(c + k * sigma)) for k in ks}, **{f"-{k}": float(np.exp(c - k * sigma)) for k in ks}}

    return {
        "debut": {"date": d[0].date().isoformat(), **niveaux(0.0)},
        "fin": {"date": d[-1].date().isoformat(), **niveaux(float(t[-1]))},
        "futur": {"date": fin_futur.date().isoformat(), **niveaux(t_fut)},
        "pente_pct_an": float(np.expm1(b) * 100), "sigma": sigma, "r2": r2,
        "z": float((np.log(v[-1]) - (a + b * t[-1])) / sigma) if sigma > 0 else 0.0,
        "dernier": float(v[-1]), "n": int(len(v)), "annees": float(t[-1]),
    }


def backtest(dates, valeurs, horizons=(60, 120, 250), pas: int = 20, min_annees: float = 3.0) -> dict:
    """À chaque origine t (une séance sur `pas`, après `min_annees` ans) : ajuste le canal sur le passé UNIQUEMENT, puis mesure
    ce qui arrive `h` séances plus tard. Par horizon :
      skill      = 1 − RMSE(droite prolongée) / RMSE(« la valeur ne bouge pas »), sur ln(valeur). > 0 = la droite aide.
      corr_z     = corrélation de rang entre z à l'origine et le rendement ln(V[t+h]/V[t]) ; < 0 = retour vers la droite.
      couv_1s/2s = part des cas où la valeur réelle tombe dans la bande ±1σ / ±2σ prolongée (nominal ≈ 68 % / 95 %).
      n, n_indep = origines testées, et nombre approximatif d'origines indépendantes (les fenêtres se chevauchent).
    """
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    v = np.log(np.asarray(valeurs, float))
    t = (d - d[0]).days.to_numpy() / JOURS_AN
    sortie = {}
    for h in horizons:
        err_c, err_n, zs, rend, in1, in2 = [], [], [], [], [], []
        for i in range(MIN_POINTS, len(v) - h, pas):
            if t[i] < min_annees:
                continue
            b, a, sigma, _ = _ajuste(t[: i + 1], v[: i + 1])
            if sigma <= 0:
                continue
            prevu, reel = a + b * t[i + h], v[i + h]
            err_c.append(reel - prevu)
            err_n.append(reel - v[i])
            zs.append((v[i] - (a + b * t[i])) / sigma)
            rend.append(reel - v[i])
            in1.append(abs(reel - prevu) <= sigma)
            in2.append(abs(reel - prevu) <= 2 * sigma)
        n = len(err_c)
        if n < 8:
            sortie[h] = {"n": n}
            continue
        rmse = lambda e: float(np.sqrt(np.mean(np.square(e))))  # noqa: E731
        sortie[h] = {
            "n": n, "n_indep": max(1, round(n * pas / h)), "skill": 1 - rmse(err_c) / rmse(err_n),
            "corr_z": float(pd.Series(zs).corr(pd.Series(rend), method="spearman")),
            "couv_1s": float(np.mean(in1)), "couv_2s": float(np.mean(in2)),
        }
    return sortie


# --------------------------------------------------------------------------------------------------------------------
# Séries pour le graphique et cône d'incertitude calibré
# --------------------------------------------------------------------------------------------------------------------
HORIZONS_CONE = (20, 60, 120, 250)
NIVEAUX = (0.10, 0.50, 0.90)          # intervalle central à 80 % : nominal de couverture = 0,80
LAMBDA = 0.94                         # lissage exponentiel de la volatilité (RiskMetrics)


def serie_canal(dates, valeurs, ks=(1, 2), pas: int = 1) -> dict:
    """Droite et bandes ±kσ AUX DATES de l'historique (pour le tracé). `pas` > 1 allège la réponse (dernier point toujours gardé)."""
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    v = np.asarray(valeurs, float)
    t = (d - d[0]).days.to_numpy() / JOURS_AN
    b, a, sigma, _ = _ajuste(t, np.log(v))
    idx = sorted(set(range(0, len(v), max(pas, 1))) | {len(v) - 1})
    c = a + b * t[idx]
    out = {"date": [d[i].date().isoformat() for i in idx], "valeur": [float(v[i]) for i in idx], "droite": np.exp(c).tolist()}
    for k in ks:
        out[f"+{k}"], out[f"-{k}"] = np.exp(c + k * sigma).tolist(), np.exp(c - k * sigma).tolist()
    return out


def _vol_ewma(lr: np.ndarray) -> np.ndarray:
    """σ journalier lissé, causal : σ[i] n'utilise que les rendements jusqu'à i (inclus)."""
    var = np.empty(len(lr))
    var[0] = np.var(lr[:20]) if len(lr) >= 20 else float(lr[0] ** 2)
    for i in range(1, len(lr)):
        var[i] = LAMBDA * var[i - 1] + (1 - LAMBDA) * lr[i] ** 2
    return np.sqrt(np.maximum(var, 1e-12))


def _rend_h(v: np.ndarray, h: int) -> np.ndarray:
    return v[h:] - v[:-h]


def _quantiles(v: np.ndarray, sig: np.ndarray, i: int, h: int, methode: str, niveaux=NIVEAUX) -> np.ndarray | None:
    """Quantiles de ln(V[i+h]/V[i]) estimés avec le passé ≤ i. 'empirique' : distribution des variations à h séances ;
    'volatilite' : mêmes variations rapportées à σ·√h au moment de leur origine, puis remises à l'échelle de la σ actuelle."""
    j = np.arange(0, i - h + 1)                      # origines dont l'arrivée (j+h) est déjà connue à l'instant i
    if len(j) < 100:
        return None
    r = v[j + h] - v[j]
    if methode == "empirique":
        return np.quantile(r, niveaux)
    z = r / (sig[j] * np.sqrt(h))
    return np.quantile(z, niveaux) * sig[i] * np.sqrt(h)


def cone(dates, valeurs, horizons=HORIZONS_CONE, methode: str = "volatilite") -> list[dict]:
    """Intervalle à 80 % (10 % / médiane / 90 %) du cours à chaque horizon, à partir du dernier cours."""
    v = np.log(np.asarray(valeurs, float))
    sig = _vol_ewma(np.diff(v, prepend=v[0]))
    last = pd.DatetimeIndex(pd.to_datetime(dates))[-1]
    out = []
    for h in horizons:
        q = _quantiles(v, sig, len(v) - 1, h, methode)
        if q is None:
            continue
        out.append({"h": int(h), "date": (last + pd.offsets.BDay(h)).date().isoformat(),
                    **{n: float(np.exp(v[-1] + x)) for n, x in zip(("bas", "median", "haut"), q)}})
    return out


def backtest_cone(dates, valeurs, horizons=HORIZONS_CONE, pas: int = 20, min_obs: int = 500) -> dict:
    """Couverture hors échantillon de l'intervalle à 80 % pour chaque méthode, avec le passé seul à chaque origine.
    Retourne {méthode: {h: {n, n_indep, couv, largeur}}} ; `couv` doit rester proche de 0,80, `largeur` = demi-largeur
    médiane en log (plus petit = plus utile à couverture égale)."""
    v = np.log(np.asarray(valeurs, float))
    sig = _vol_ewma(np.diff(v, prepend=v[0]))
    res = {}
    for m in ("empirique", "volatilite"):
        res[m] = {}
        for h in horizons:
            dans, larg = [], []
            for i in range(min_obs, len(v) - h, pas):
                q = _quantiles(v, sig, i, h, m)
                if q is None:
                    continue
                reel = v[i + h] - v[i]
                dans.append(q[0] <= reel <= q[2])
                larg.append((q[2] - q[0]) / 2)
            n = len(dans)
            res[m][h] = {"n": n} if n < 8 else {"n": n, "n_indep": max(1, round(n * pas / h)), "couv": float(np.mean(dans)),
                                                 "largeur": float(np.median(larg))}
    return res


def meilleure_methode(bt: dict) -> tuple[str, float | None]:
    """Méthode dont la couverture moyenne s'écarte le moins de 80 % (et cette couverture) ; None si rien n'est mesurable."""
    scores = {}
    for m, par_h in bt.items():
        c = [x["couv"] for x in par_h.values() if "couv" in x]
        if c:
            scores[m] = float(np.mean(c))
    if not scores:
        return "volatilite", None
    m = min(scores, key=lambda k: abs(scores[k] - 0.80))
    return m, scores[m]


# --------------------------------------------------------------------------------------------------------------------
# Zone actuelle dans le canal et temps que le titre y passe (pastille de couleur des tableaux Marché / Tableau de bord)
# --------------------------------------------------------------------------------------------------------------------
BORNES_ZONES = (-2.0, -1.0, 0.0, 1.0, 2.0)      # 6 zones : < −2σ, −2σ à −1σ, −1σ à 0, 0 à +1σ, +1σ à +2σ, > +2σ
HORIZON_SEJOUR = 5                              # « il y reste » = encore dans la même zone 5 séances plus tard
MIN_ZONE = 20                                   # en dessous de 20 occurrences, la probabilité de rester n'est pas estimée


def zone_canal(dates, valeurs) -> dict | None:
    """Zone actuelle du cours dans le canal de régression log-linéaire de TOUT l'historique, et temps que le titre passe dans chaque zone.

    `parts` : part des séances passées dans chacune des 6 zones (%) ; `reste` : probabilité d'être encore dans la même zone `HORIZON_SEJOUR`
    séances plus tard (None si trop peu d'occurrences) ; `depuis` : nb de séances consécutives dans la zone actuelle ; `zone` : indice 0..5.
    `droite` et `sigma` permettent de recalculer la zone avec un cours en direct : z = ln(prix / droite) / σ. Description, pas une prévision."""
    d = pd.DatetimeIndex(pd.to_datetime(dates))
    v = np.asarray(valeurs, float)
    if len(v) < MIN_POINTS or (v <= 0).any():
        return None
    t = (d - d[0]).days.to_numpy() / JOURS_AN
    b, a, sigma, r2 = _ajuste(t, np.log(v))
    if sigma <= 0:
        return None
    z = (np.log(v) - (a + b * t)) / sigma
    zi = np.digitize(z, BORNES_ZONES)
    parts = (np.bincount(zi, minlength=6) / len(zi) * 100).tolist()
    reste = []
    for k in range(6):
        origine = zi[:-HORIZON_SEJOUR] == k
        reste.append(float(np.mean(zi[HORIZON_SEJOUR:][origine] == k) * 100) if origine.sum() >= MIN_ZONE else None)
    depuis = int(np.argmax(zi[::-1] != zi[-1])) if (zi != zi[-1]).any() else len(zi)
    return {"z": float(z[-1]), "zone": int(zi[-1]), "depuis": depuis, "parts": parts, "reste": reste,
            "droite": float(np.exp(a + b * t[-1])), "sigma": float(sigma), "pente_pct_an": float(np.expm1(b) * 100),
            "r2": float(r2), "n": int(len(v)), "date": d[-1].date().isoformat()}
