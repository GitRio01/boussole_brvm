r"""Audit des données collectées, avant mise en ligne. LECTURE SEULE : n'écrit rien dans la base.

    ..\.venv\Scripts\python.exe -m scripts.audit_donnees

Chaque contrôle est classé : BLOQUANT (à corriger avant la mise en ligne), ATTENTION (à connaître, à afficher ou corriger),
INFO (constat sans gravité), OK. Le rapport est imprimé et enregistré dans data/audit/ (Markdown + CSV des cas à examiner).
Principe : un chiffre faux est pire qu'un chiffre absent ; une anomalie est listée, jamais corrigée en silence.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select

from app import models  # noqa: F401
from app.config import PROJECT_ROOT
from app.database import SessionLocal, engine
from scripts.corriger_donnees import RETOUR_PIC, SEUIL_PIC
from app.models import (Bond, BondPayment, BondQuote, BalanceSheet, CollectionRun, CorporateAction, Document, Dividend, FinancialStatement,
                        Instrument, MacroIndicator, MacroObservation, MarketPrice, NewsArticle, PaidDividend)

R: list[tuple[str, str, str, str, str]] = []      # (gravité, domaine, contrôle, résultat, détail)
CAS: list[pd.DataFrame] = []                      # cas à examiner (export CSV)
AUJ = date.today()


def add(grav: str, dom: str, ctrl: str, res: str, detail: str = "") -> None:
    R.append((grav, dom, ctrl, res, detail))


def lister(df: pd.DataFrame, n: int = 8) -> str:
    return " ; ".join(str(x) for x in df.head(n).tolist()) + (f" … (+{len(df) - n})" if len(df) > n else "")


def df_of(db, model, cols=None) -> pd.DataFrame:
    cols = cols or [c.name for c in model.__table__.columns]
    return pd.DataFrame(db.execute(select(*[getattr(model, c) for c in cols])).all(), columns=cols)


def saut(d: pd.DataFrame) -> pd.Series:
    """« TICKER jj/mm/aaaa (+x %) », du plus grand saut au plus petit."""
    d = d.sort_values("ret", key=lambda x: x.abs(), ascending=False)
    return pd.Series([f"{t} {dt:%d/%m/%Y} ({100 * r:+.0f} %)" for t, dt, r in zip(d["ticker"], d["date"], d["ret"])], dtype=object)


def exporter(nom: str, df: pd.DataFrame) -> None:
    if len(df):
        CAS.append(df.assign(controle=nom))


# ------------------------------------------------------------------------------------------------------------------------------
def audit_cours(db, inst: pd.DataFrame) -> None:
    D = "Cours"
    p = pd.DataFrame(db.execute(select(MarketPrice.id, MarketPrice.instrument_id, MarketPrice.session_date, MarketPrice.open, MarketPrice.high,
                                       MarketPrice.low, MarketPrice.close, MarketPrice.volume, MarketPrice.variation, MarketPrice.source)).all(),
                     columns=["id", "iid", "date", "open", "high", "low", "close", "volume", "variation", "source"])
    if p.empty:
        add("BLOQUANT", D, "Présence de données", "Table des cours vide", "")
        return
    p["date"] = pd.to_datetime(p["date"])
    p = p.merge(inst[["id", "ticker", "instrument_type"]].rename(columns={"id": "iid"}), on="iid", how="left")
    add("INFO", D, "Volume de données", f"{len(p):,}".replace(",", " ") + f" lignes, {p['ticker'].nunique()} instruments, du {p['date'].min():%d/%m/%Y} au {p['date'].max():%d/%m/%Y}")

    orph = p[p["ticker"].isna()]
    add("BLOQUANT" if len(orph) else "OK", D, "Cours sans instrument", f"{len(orph)} ligne(s)")
    dup = p[p.duplicated(["iid", "date"], keep=False)]
    add("BLOQUANT" if len(dup) else "OK", D, "Doublons (titre, date)", f"{len(dup)} ligne(s)"); exporter("doublons_cours", dup[["ticker", "date", "close", "source"]])
    mauvais = p[p["close"].isna() | (p["close"] <= 0)]
    add("BLOQUANT" if len(mauvais) else "OK", D, "Clôture absente ou ≤ 0", f"{len(mauvais)} ligne(s)", lister(mauvais["ticker"].astype(str) + " " + mauvais["date"].dt.strftime("%d/%m/%Y")))
    exporter("cloture_invalide", mauvais[["ticker", "date", "close", "source"]])
    fut = p[p["date"].dt.date > AUJ]
    add("BLOQUANT" if len(fut) else "OK", D, "Dates dans le futur", f"{len(fut)} ligne(s)")
    we = p[p["date"].dt.dayofweek >= 5]
    add("ATTENTION" if len(we) else "OK", D, "Séances un samedi ou dimanche (la BRVM ne cote pas)", f"{len(we)} ligne(s)", lister(we["ticker"].astype(str) + " " + we["date"].dt.strftime("%d/%m/%Y")))
    exporter("cours_week_end", we[["ticker", "date", "close", "source"]])
    neg = p[p["volume"] < 0]
    add("BLOQUANT" if len(neg) else "OK", D, "Volume négatif", f"{len(neg)} ligne(s)")

    ohl = p.dropna(subset=["high", "low"])
    inc = ohl[(ohl["high"] < ohl["low"] - 1e-9) | (ohl["close"] > ohl["high"] + 1e-9) | (ohl["close"] < ohl["low"] - 1e-9)]
    add("ATTENTION" if len(inc) else "OK", D, "Incohérence bas / haut / clôture (haut < bas, clôture hors [bas, haut])", f"{len(inc)} ligne(s) sur {len(ohl)}",
        lister(inc["ticker"].astype(str) + " " + inc["date"].dt.strftime("%d/%m/%Y")))
    exporter("ohlc_incoherent", inc[["ticker", "date", "open", "high", "low", "close", "source"]])
    sans = 100 * p[["open", "high", "low"]].isna().all(axis=1).mean()
    add("INFO", D, "Lignes sans ouverture / haut / bas", f"{sans:.0f} % (historique ancien : seule la clôture est connue ; le tableau Marché affiche « — »)")
    add("INFO", D, "Répartition par source", " ; ".join(f"{k} : {v}" for k, v in p["source"].value_counts().head(8).items()))

    # sauts de cours : un fractionnement non enregistré fausse tous les rendements et les prévisions
    acts = {(r.iid, pd.Timestamp(r.d)) for r in pd.DataFrame(db.execute(select(CorporateAction.instrument_id, CorporateAction.action_date)).all(),
                                                             columns=["iid", "d"]).itertuples()}
    p = p[p["close"] > 0].sort_values(["iid", "date"])
    p["prev"] = p.groupby("iid")["close"].shift()
    p["pdate"] = p.groupby("iid")["date"].shift()
    p["ret"] = p["close"] / p["prev"] - 1
    def expl(r):
        return any((r.iid, r.date + timedelta(days=k)) in acts for k in range(-4, 5))
    gros = p[(p["ret"].abs() > 0.25) & (p["instrument_type"] == "action")].copy()
    gros["opération_enregistrée"] = pd.Series([expl(r) for r in gros.itertuples()], index=gros.index, dtype=bool)
    nonexp = gros[~gros["opération_enregistrée"]]
    add("ATTENTION" if len(nonexp) else "OK", D, "Variations > 25 % en une séance sans opération sur titre enregistrée", f"{len(nonexp)} cas ({nonexp['ticker'].nunique()} titres)",
        lister(saut(nonexp)))
    exporter("saut_cours_non_explique", nonexp[["ticker", "date", "prev", "close", "ret"]])
    p["next"] = p.groupby("iid")["close"].shift(-1)
    pic = (p["ret"].abs() > SEUIL_PIC) & ((p["next"] / p["prev"] - 1).abs() < RETOUR_PIC)  # saut puis retour au niveau d'avant : erreur de saisie
    pics = p[pic & (p["instrument_type"] == "action")]
    add("BLOQUANT" if len(pics) else "OK", D, "Pics isolés (écart > 20 % une seule séance, retour au niveau d'avant le lendemain) : erreurs de saisie de la source, faussent volatilité et indicateurs",
        f"{len(pics)} cas ({pics['ticker'].nunique()} titres)", lister(saut(pics)))
    exporter("pics_isoles", pics[["ticker", "date", "prev", "close", "next", "source"]])
    ech = p[(p["ret"].abs() > 0.60) & ~pic & (p["instrument_type"] == "action") & ~p.index.isin(gros[gros["opération_enregistrée"]].index)]
    add("BLOQUANT" if len(ech) else "OK", D, "Sauts > 60 % (probable fractionnement ou changement d'échelle non ajusté : fausse les prévisions)", f"{len(ech)} cas",
        lister(saut(ech)))

    # variation stockée vs recalculée
    ok = p.dropna(subset=["variation", "ret"])
    ec = ok[(100 * ok["ret"] - ok["variation"]).abs() > 0.5]
    add("ATTENTION" if len(ec) / max(len(ok), 1) > 0.02 else "INFO", D, "Variation stockée ≠ variation recalculée sur les clôtures (écart > 0,5 pt)",
        f"{len(ec)} lignes sur {len(ok)} ({100 * len(ec) / max(len(ok), 1):.1f} %) : surtout les séances qui suivent un trou de collecte")

    # fraîcheur
    last = p.groupby("ticker")["date"].max()
    dern = last.max()
    retard = np.busday_count(dern.date(), AUJ)
    add("ATTENTION" if retard > 3 else "OK", D, "Fraîcheur : dernière séance en base", f"{dern:%a %d/%m/%Y} ({retard} jours ouvrés avant aujourd'hui)")
    act = p[p["instrument_type"] == "action"].groupby("ticker")["date"].agg(["max", "count"])
    vieux = act[act["max"] < dern - pd.Timedelta(days=30)]
    add("INFO", D, "Actions sans cours depuis plus de 30 jours (radiées, peu liquides ou collecte interrompue)", f"{len(vieux)} titre(s)", lister(vieux.index.to_series()))
    court = act[act["count"] < 250]
    add("INFO", D, "Actions avec moins de 250 séances (indicateurs et prévisions limités)", f"{len(court)} titre(s)", lister(court.index.to_series()))
    # séances manquantes récentes vs calendrier de l'indice
    idx = p[p["ticker"] == "BRVMC"]["date"]
    if len(idx):
        cal = set(idx[idx >= dern - pd.Timedelta(days=90)])
        n_act = p[(p["instrument_type"] == "action") & (p["date"].isin(cal))].groupby("date").size()
        pannes = n_act[n_act < 0.5 * n_act.median()]
        add("ATTENTION" if len(pannes) else "OK", D, "Jours récents où moins de la moitié des actions habituelles sont présentes (panne de collecte ou de source)", f"{len(pannes)} jour(s) sur 90",
            lister(pd.Series(pannes.index.strftime("%d/%m/%Y"))))


def audit_instruments(db, inst: pd.DataFrame) -> pd.DataFrame:
    D = "Instruments"
    add("INFO", D, "Répartition par type", " ; ".join(f"{k} : {v}" for k, v in inst["instrument_type"].value_counts().items()))
    nom = inst[inst["name"].isna() | (inst["name"].astype(str).str.strip() == "")]
    add("ATTENTION" if len(nom) else "OK", D, "Instruments sans nom", f"{len(nom)}", lister(nom["ticker"]))
    sect = inst[(inst["instrument_type"] == "action") & inst["sector"].isna()]
    add("ATTENTION" if len(sect) else "OK", D, "Actions sans secteur", f"{len(sect)}", lister(sect["ticker"]))
    pays = inst[(inst["instrument_type"] == "action") & inst["country"].isna()]
    add("ATTENTION" if len(pays) else "OK", D, "Actions sans pays", f"{len(pays)}", lister(pays["ticker"]))
    dupn = inst[inst["name"].notna() & inst.duplicated("name", keep=False) & (inst["instrument_type"] == "action")]
    add("ATTENTION" if len(dupn) else "OK", D, "Deux tickers pour un même nom (doublon d'instrument)", f"{len(dupn)}", lister(dupn.sort_values("name")["ticker"] + " / " + dupn.sort_values("name")["name"].astype(str)))
    n_p = pd.Series(dict(db.execute(select(MarketPrice.instrument_id, __import__("sqlalchemy").func.count()).group_by(MarketPrice.instrument_id)).all()))
    sans = inst[~inst["id"].isin(n_p.index) & (inst["instrument_type"] != "obligation")]
    add("ATTENTION" if len(sans) else "OK", D, "Actions et indices sans aucun cours", f"{len(sans)}", lister(sans["ticker"]))
    ops = df_of(db, CorporateAction)
    if len(ops):
        mauv = ops[(ops["ratio"] <= 0) | ops["ratio"].isna()]
        add("BLOQUANT" if len(mauv) else "OK", D, "Opérations sur titres avec ratio ≤ 0", f"{len(mauv)}")
        add("INFO", D, "Opérations sur titres enregistrées", f"{len(ops)} sur {ops['instrument_id'].nunique()} titres")
    else:
        add("ATTENTION", D, "Opérations sur titres (fractionnements)", "aucune enregistrée : les cours ne sont jamais ajustés", "")
    return inst


def audit_actualites(db, inst: pd.DataFrame) -> None:
    D = "Actualités"
    a = df_of(db, NewsArticle, ["id", "source", "url", "content_hash", "title", "content", "published_at", "ticker", "sentiment", "sentiment_model"])
    if a.empty:
        add("ATTENTION", D, "Présence de données", "aucune actualité", ""); return
    a["published_at"] = pd.to_datetime(a["published_at"])
    add("INFO", D, "Volume", f"{len(a)} articles, {a['source'].nunique()} sources, du {a['published_at'].min():%d/%m/%Y} au {a['published_at'].max():%d/%m/%Y}")
    d = a[a.duplicated("content_hash", keep=False)]
    add("ATTENTION" if len(d) else "OK", D, "Contenus identiques sous des URL différentes", f"{len(d)} articles")
    add("ATTENTION" if a["published_at"].isna().mean() > 0.05 else "INFO", D, "Articles sans date de publication", f"{100 * a['published_at'].isna().mean():.1f} %")
    f = a[a["published_at"].dt.date > AUJ] if a["published_at"].notna().any() else a.iloc[0:0]
    add("BLOQUANT" if len(f) else "OK", D, "Dates de publication dans le futur", f"{len(f)}")
    vide = a[a["content"].isna() | (a["content"].astype(str).str.len() < 80)]
    add("ATTENTION" if len(vide) / len(a) > 0.1 else "INFO", D, "Articles sans texte exploitable (< 80 caractères)", f"{len(vide)} ({100 * len(vide) / len(a):.0f} %)")
    s = a["sentiment"].dropna()
    hors = s[(s < -1) | (s > 1)]
    add("BLOQUANT" if len(hors) else "OK", D, "Sentiment hors de [-1, 1]", f"{len(hors)}")
    add("INFO", D, "Articles notés (sentiment calculé)", f"{100 * a['sentiment'].notna().mean():.0f} %", f"modèles : {', '.join(a['sentiment_model'].dropna().unique()[:5])}")
    inconnus = a[a["ticker"].notna() & ~a["ticker"].isin(inst["ticker"])]
    add("ATTENTION" if len(inconnus) else "OK", D, "Articles liés à un ticker absent de la base", f"{len(inconnus)}", lister(inconnus["ticker"].drop_duplicates()))
    add("INFO", D, "Articles rattachés à un titre", f"{100 * a['ticker'].notna().mean():.0f} %")
    age = max((pd.Timestamp(AUJ) - a["published_at"].max()).days, 0)
    add("ATTENTION" if age > 10 else "OK", D, "Fraîcheur : dernier article", f"il y a {age} jours")


def audit_documents(db, inst: pd.DataFrame) -> None:
    D = "Documents"
    d = df_of(db, Document, ["id", "source", "doc_type", "url", "title", "ticker", "published_at", "text", "needs_ocr", "content_hash"])
    if d.empty:
        add("ATTENTION", D, "Présence de données", "aucun document", ""); return
    add("INFO", D, "Volume", f"{len(d)} documents ; types : " + ", ".join(f"{k} {v}" for k, v in d["doc_type"].value_counts().head(6).items()))
    add("ATTENTION" if d["needs_ocr"].sum() else "OK", D, "Documents en attente d'OCR (texte non lu)", f"{int(d['needs_ocr'].sum())}")
    vide = d[(d["text"].isna() | (d["text"].astype(str).str.len() < 50)) & ~d["needs_ocr"]]
    add("ATTENTION" if len(vide) / len(d) > 0.1 else "INFO", D, "Documents sans texte et non marqués OCR", f"{len(vide)} ({100 * len(vide) / len(d):.0f} %)")
    add("INFO", D, "Documents rattachés à un titre", f"{100 * d['ticker'].notna().mean():.0f} %")
    inc = d[d["ticker"].notna() & ~d["ticker"].isin(inst["ticker"])]
    add("ATTENTION" if len(inc) else "OK", D, "Documents liés à un ticker absent de la base", f"{len(inc)}", lister(inc["ticker"].drop_duplicates()))
    dup = d[d["content_hash"].notna() & d.duplicated("content_hash", keep=False)]
    add("INFO", D, "Documents au contenu identique (copies)", f"{len(dup)}")


def audit_fondamentaux(db, inst: pd.DataFrame) -> None:
    D = "Fondamentaux"
    tk = set(inst["ticker"])
    div = df_of(db, Dividend)
    if len(div):
        add("INFO", D, "Dividendes Sika", f"{len(div)} lignes, {div['ticker'].nunique()} titres, exercices {int(div['year'].min())}-{int(div['year'].max())}")
        bad = div[(div["amount"].notna() & (div["amount"] < 0)) | (div["yield_pct"].notna() & ((div["yield_pct"] < 0) | (div["yield_pct"] > 40)))]
        add("ATTENTION" if div["ticker"].isna().mean() > 0.5 else "OK", D, "Dividendes Sika non rattachés à un titre (inutilisables par la plateforme)", f"{int(div['ticker'].isna().sum())} sur {len(div)}")
        add("ATTENTION" if len(bad) else "OK", D, "Dividendes négatifs ou rendement > 40 %", f"{len(bad)}", lister(bad["company"].astype(str) + " " + bad["year"].astype(str)))
        exporter("dividendes_aberrants", bad[["company", "ticker", "year", "amount", "yield_pct"]])
        inc = div[div["ticker"].notna() & ~div["ticker"].isin(tk)]
        add("ATTENTION" if len(inc) else "OK", D, "Dividendes liés à un ticker absent", f"{len(inc)}", lister(inc["ticker"].drop_duplicates()))
    else:
        add("INFO", D, "Dividendes Sika", "aucun")
    pd_ = df_of(db, PaidDividend)
    if len(pd_):
        add("INFO", D, "Dividendes versés (documents)", f"{len(pd_)} lignes ; échelle : " + ", ".join(f"{k} {v}" for k, v in pd_["scale_status"].value_counts().items()))
        bad = pd_[pd_["net_per_share"] <= 0]
        add("BLOQUANT" if len(bad) else "OK", D, "Dividende versé ≤ 0", f"{len(bad)}")
        brut = pd_[pd_["gross_per_share"].notna() & (pd_["gross_per_share"] < pd_["net_per_share"])]
        add("ATTENTION" if len(brut) else "OK", D, "Dividende brut < net", f"{len(brut)}", lister(brut["ticker"].astype(str) + " " + brut["year"].astype(str)))
        incert = pd_[pd_["scale_status"].astype(str).str.contains("incert|inconnu|non", case=False, regex=True)]
        add("ATTENTION" if len(incert) else "OK", D, "Dividendes d'échelle incertaine", f"{len(incert)}", lister(incert["ticker"].astype(str) + " " + incert["year"].astype(str)))
    fs = df_of(db, FinancialStatement)
    if len(fs):
        add("INFO", D, "États financiers Sika", f"{len(fs)} lignes, {fs['ticker'].nunique()} titres, exercices {int(fs['year'].min())}-{int(fs['year'].max())}")
        dup = fs[fs.duplicated(["ticker", "year"], keep=False)]
        add("ATTENTION" if len(dup) else "OK", D, "Doublons (titre, exercice) dans les états financiers", f"{len(dup)}")
        mq = fs[fs["eps"].isna() & fs["net_income"].isna()]
        add("INFO", D, "Exercices sans résultat net ni BNPA", f"{len(mq)} sur {len(fs)}")
    bs = df_of(db, BalanceSheet)
    if len(bs):
        add("INFO", D, "Bilans extraits des documents", f"{len(bs)} lignes, {bs['ticker'].nunique()} titres")
        neg = bs[(bs["total_assets"].notna() & (bs["total_assets"] <= 0))]
        add("BLOQUANT" if len(neg) else "OK", D, "Total actif ≤ 0", f"{len(neg)}", lister(neg["ticker"].astype(str) + " " + neg["year"].astype(str)))
        inc = bs[bs["equity"].notna() & bs["total_assets"].notna() & (bs["equity"] > bs["total_assets"] * 1.001)]
        add("ATTENTION" if len(inc) else "OK", D, "Capitaux propres supérieurs au total de l'actif (extraction probablement fausse)", f"{len(inc)}", lister(inc["ticker"].astype(str) + " " + inc["year"].astype(str)))
        exporter("bilans_incoherents", inc[["ticker", "year", "total_assets", "equity", "doc_url"]])
        if len(fs):
            j = bs.merge(fs[["ticker", "year", "net_income"]], on=["ticker", "year"], suffixes=("_bilan", "_sika"))
            j = j[j["net_income_bilan"].notna() & j["net_income_sika"].notna() & (j["net_income_sika"].abs() > 1)]
            ecart = j[((j["net_income_bilan"] - j["net_income_sika"]).abs() / j["net_income_sika"].abs()) > 0.15]
            add("ATTENTION" if len(ecart) else "OK", D, "Résultat net du bilan ≠ résultat net Sika (écart > 15 %) : unités ou extraction à vérifier",
                f"{len(ecart)} sur {len(j)} comparés", lister(ecart["ticker"].astype(str) + " " + ecart["year"].astype(str)))
            exporter("resultat_net_ecart", ecart[["ticker", "year", "net_income_bilan", "net_income_sika"]])
    actions = set(inst.loc[inst["instrument_type"] == "action", "ticker"])
    cov = len(set(fs["ticker"]) & actions) if len(fs) else 0
    add("INFO", D, "Actions avec des états financiers", f"{cov} sur {len(actions)}")


def audit_obligations(db) -> None:
    D = "Obligations"
    b = df_of(db, Bond, ["id", "code", "name", "category", "coupon_rate", "issue_year", "maturity_year", "periodicity"])
    if b.empty:
        add("ATTENTION", D, "Présence de données", "aucune obligation en base (le bloc du tableau de bord sera vide)", ""); return
    q = df_of(db, BondQuote, ["bond_id", "quote_date", "price_value", "last_coupon_amount"])
    add("INFO", D, "Volume", f"{len(b)} emprunts, {len(q)} cotations")
    mat = b[b["maturity_year"].notna() & b["issue_year"].notna() & (b["maturity_year"] < b["issue_year"])]
    add("BLOQUANT" if len(mat) else "OK", D, "Échéance antérieure à l'émission", f"{len(mat)}", lister(mat["code"]))
    taux = b[b["coupon_rate"].notna() & ((b["coupon_rate"] <= 0) | (b["coupon_rate"] > 15))]
    add("ATTENTION" if len(taux) else "OK", D, "Taux nominal ≤ 0 ou > 15 %", f"{len(taux)}", lister(taux["code"]))
    add("INFO", D, "Emprunts sans échéance lisible", f"{int(b['maturity_year'].isna().sum())} sur {len(b)}")
    if len(q):
        q["quote_date"] = pd.to_datetime(q["quote_date"])
        age = (pd.Timestamp(AUJ) - q["quote_date"].max()).days
        add("ATTENTION" if age > 7 else "OK", D, "Fraîcheur : dernière cotation", f"{q['quote_date'].max():%d/%m/%Y} (il y a {age} jours)")
        neg = q[q["price_value"].notna() & (q["price_value"] <= 0)]
        add("BLOQUANT" if len(neg) else "OK", D, "Cours d'obligation ≤ 0", f"{len(neg)}")
        derniere = q[q["quote_date"] == q["quote_date"].max()]
        add("INFO", D, "Emprunts cotés à la dernière collecte", f"{len(derniere)} sur {len(b)}")
        sans = derniere[derniere["last_coupon_amount"].isna()]
        add("INFO", D, "Cotés sans dernier coupon (rendement non affiché)", f"{len(sans)}")
    else:
        add("ATTENTION", D, "Cotations", "aucune cotation", "")


def audit_macro_et_journal(db) -> None:
    D = "Macro"
    o = df_of(db, MacroObservation, ["series", "obs_date", "value", "unit"])
    if len(o):
        o["obs_date"] = pd.to_datetime(o["obs_date"])
        add("INFO", D, "Observations BCEAO", f"{len(o)} lignes, {o['series'].nunique()} séries, jusqu'au {o['obs_date'].max():%d/%m/%Y}")
        dup = o[o.duplicated(["series", "obs_date"], keep=False)]
        add("ATTENTION" if len(dup) else "OK", D, "Doublons (série, date)", f"{len(dup)}")
        age = (pd.Timestamp(AUJ) - o["obs_date"].max()).days
        add("ATTENTION" if age > 120 else "OK", D, "Fraîcheur : dernière observation", f"il y a {age} jours")
    else:
        add("INFO", D, "Observations BCEAO", "aucune")
    m = df_of(db, MacroIndicator, ["indicator", "period_date", "value"])
    add("INFO", D, "Indicateurs macro (ancienne table)", f"{len(m)} lignes")
    J = "Collecte"
    j = df_of(db, CollectionRun)
    if j.empty:
        add("ATTENTION", J, "Journal de collecte", "vide : impossible de prouver que la collecte tourne", ""); return
    j["started_at"] = pd.to_datetime(j["started_at"])
    dern = j.sort_values("started_at").groupby("step").tail(1)
    for r in dern.itertuples():
        age = (datetime.now(timezone.utc).replace(tzinfo=None) - r.started_at.to_pydatetime()).days
        grav = "ATTENTION" if (r.status not in ("ok",) or age > 3) else "OK"
        add(grav, J, f"Dernière exécution : {r.step}", f"{r.status}, il y a {age} j, {r.n_items} éléments", (r.message if isinstance(r.message, str) else "")[:160])
    err = j[(j["status"] == "erreur") & (j["started_at"] > datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=14))]
    add("ATTENTION" if len(err) else "OK", J, "Exécutions en erreur sur 14 jours", f"{len(err)}", lister(err["step"].drop_duplicates()))


# ------------------------------------------------------------------------------------------------------------------------------
def main() -> None:
    print("Base :", engine.url.render_as_string(hide_password=True), "| moteur :", engine.dialect.name)
    if engine.dialect.name == "sqlite":
        add("ATTENTION", "Environnement", "Base auditée", "SQLite locale : ce n'est pas la base Supabase de production (vérifier DATABASE_URL)", "")
    with SessionLocal() as db:
        inst = df_of(db, Instrument, ["id", "ticker", "code", "country", "instrument_type", "name", "sector"])
        for f in (lambda: audit_cours(db, inst), lambda: audit_instruments(db, inst), lambda: audit_actualites(db, inst), lambda: audit_documents(db, inst),
                  lambda: audit_fondamentaux(db, inst), lambda: audit_obligations(db), lambda: audit_macro_et_journal(db)):
            try:
                f()
            except Exception as e:                                   # un contrôle qui plante est lui-même un résultat
                import traceback; traceback.print_exc()
                add("ATTENTION", "Audit", "Contrôle non exécuté", type(e).__name__, str(e)[:200])
    rap = pd.DataFrame(R, columns=["gravité", "domaine", "contrôle", "résultat", "détail"])
    ordre = {"BLOQUANT": 0, "ATTENTION": 1, "INFO": 2, "OK": 3}
    rap = rap.sort_values("gravité", key=lambda s: s.map(ordre), kind="stable")
    out = PROJECT_ROOT / "data" / "audit"; out.mkdir(parents=True, exist_ok=True)
    tag = datetime.now().strftime("%Y%m%d_%H%M")
    cnt = rap["gravité"].value_counts()
    lignes = [f"# Audit des données — {datetime.now():%d/%m/%Y %H:%M}", "",
              f"**{cnt.get('BLOQUANT', 0)} bloquant(s), {cnt.get('ATTENTION', 0)} attention, {cnt.get('INFO', 0)} info, {cnt.get('OK', 0)} OK.**", ""]
    for g in ("BLOQUANT", "ATTENTION", "INFO", "OK"):
        sub = rap[rap["gravité"] == g]
        if sub.empty:
            continue
        lignes += [f"## {g}", ""]
        for r in sub.itertuples():
            lignes.append(f"- **[{r.domaine}] {r.contrôle}** : {r.résultat}" + (f"\n  - {r.détail}" if r.détail else ""))
        lignes.append("")
    (out / f"audit_{tag}.md").write_text("\n".join(lignes), encoding="utf-8")
    if CAS:
        pd.concat(CAS, ignore_index=True).to_csv(out / f"audit_{tag}_cas.csv", index=False, encoding="utf-8-sig")
    print("\n".join(lignes))
    print(f"\nRapport : {out / f'audit_{tag}.md'}" + (f"\nCas à examiner : {out / f'audit_{tag}_cas.csv'}" if CAS else ""))


if __name__ == "__main__":
    main()
