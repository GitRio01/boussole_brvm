r"""Extrait les dividendes (montant par action, exercice, dates de détachement et de paiement) des documents officiels déjà en base.

    ..\.venv\Scripts\python.exe -m scripts.extraire_dividendes

Sources (les fichiers dividendes_esv.csv et dividendes_richbourse.csv, produits par scripts.collecter_dividendes_web, s'ajoutent s'ils existent),
de la plus fiable à la moins fiable : calendriers de paiement BRVM (montant payé + dates réelles) > avis de paiement >
communiqués d'émetteurs > convocations d'AG et projets de résolution (montant PROPOSÉ). Rien n'est écrit en base : le script produit
data/raw/dividendes_extraits.csv, le compare aux montants Sika déjà en base et liste ce qu'il n'a pas pu lire (noms inconnus, documents
sans montant). On relit ce rapport avant de l'intégrer au simulateur.
"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import Document
from app.models import Instrument, MarketPrice, PaidDividend
from app.nlp.dividendes import MAX_PAR_ACTION, date_paiement_plausible, facteurs_echelle, meilleur_par_exercice, retenir, parse_calendrier, parse_resolution, ticker_calendrier
from app.routers.fundamentals import dividend_map

# Part nette du dividende brut (retenue à la source par pays), utilisée seulement pour COMPARER à Sika (montants nets) quand le net n'est pas lu
# Constaté en comparant les bruts lus aux nets de Sika : Côte d'Ivoire 90 % jusqu'à l'exercice 2023, 88 % à partir de 2024 ; Mali 93 % (2025).
PART_NETTE = {"CI": 0.88, "SN": 0.90, "BJ": 0.95, "NE": 0.93, "BF": 0.875, "ML": 0.93, "TG": 0.87, "GW": 0.90}


def part_nette(ticker: str, exercice: int) -> float:
    pays = ticker.rsplit(".", 1)[-1]
    if pays == "CI":
        return 0.90 if exercice <= 2023 else 0.88
    return PART_NETTE.get(pays, 0.88)
TYPES_AG = {"convocations_ag": "ag", "projets_resolution": "ag", "communiques_emetteurs": "communique", "avis": "avis"}


def ajuster_echelle(df: pd.DataFrame) -> pd.DataFrame:
    """Ramène les montants lus à l'échelle des cours (ajustés des fractionnements, comme Sika) et calcule le rendement au paiement."""
    # Certaines fiches Sika donnent le dividende BRUT : si la référence égale le brut lu (à 1,5 % près) alors que le net lu est plus bas,
    # on ramène la référence au net avec la même retenue, pour ne pas écarter à tort un montant correct.
    brut_sika = (df.brut.notna() & df.sika.notna() & ((df.brut - df.sika).abs() / df.sika.replace(0, float("nan")) < 0.015) & (df.net_compare < df.sika * 0.97))
    df["sika_brut"] = brut_sika
    df.loc[brut_sika, "sika"] = (df.loc[brut_sika, "sika"] * df.loc[brut_sika, "net_compare"] / df.loc[brut_sika, "brut"]).round(2)
    fac, statut = {}, {}
    for t, g in df.groupby("ticker"):
        rap = {int(r.exercice): r.net_compare / r.sika for r in g.itertuples() if pd.notna(r.sika) and r.sika and pd.notna(r.net_compare)}
        for y, (f, st) in facteurs_echelle(rap, sorted(int(x) for x in g.exercice)).items():
            fac[(t, y)], statut[(t, y)] = f, st
    df["facteur"] = [fac.get((r.ticker, int(r.exercice))) for r in df.itertuples()]
    df["statut_echelle"] = [statut.get((r.ticker, int(r.exercice))) for r in df.itertuples()]
    df["net_ajuste"] = (df.net_compare / df.facteur).round(2)
    df["ecart_apres"] = ((df.net_ajuste - df.sika).abs() / df.sika).round(3)
    # Sika donne parfois le BRUT (après fractionnement) : brut du document / facteur = Sika à 1,6 % près alors que le net est plus bas. Ce n'est pas un
    # désaccord : la référence est brute, le net des documents est le bon (dividend_map préfère alors les documents à Sika pour cet exercice).
    brut_apres = (df.brut.notna() & df.sika.notna() & df.facteur.notna() & ((df.brut / df.facteur - df.sika).abs() / df.sika < 0.016) & (df.net_ajuste < df.sika * 0.97))
    df["sika_brut_apres_echelle"] = brut_apres
    df.loc[brut_apres, "ecart_apres"] = 0.0
    rend = []
    with SessionLocal() as db:
        ids = {i.ticker: i.id for i in db.scalars(select(Instrument))}
        for r in df.itertuples():
            d = pd.to_datetime(r.paiement).date() if pd.notna(r.paiement) else pd.Timestamp(int(r.exercice) + 1, 6, 1).date()
            c = db.scalar(select(MarketPrice.close).where(MarketPrice.instrument_id == ids.get(r.ticker, -1), MarketPrice.session_date >= d)
                          .order_by(MarketPrice.session_date).limit(1))
            rend.append(round(100 * r.net_ajuste / c, 2) if c and pd.notna(r.net_ajuste) else None)
    df["rendement_net_pct"] = rend
    return df


def ecrire(lignes: list[dict]) -> None:
    """Upsert (ticker, exercice) dans dividendes_verses."""
    with SessionLocal() as db:
        for r in lignes:
            exo = int(r["exercice"])
            key = f"{r['ticker']}|{exo}"
            ligne = db.scalar(select(PaidDividend).where(PaidDividend.key == key)) or PaidDividend(key=key, ticker=r["ticker"], year=exo)
            f = int(r["facteur"])
            brut = r.get("brut") if pd.notna(r.get("brut")) else None
            ligne.net_per_share = float(r["net_ajuste"])
            ligne.gross_per_share = round(float(brut) / f, 2) if brut is not None else None
            ligne.ex_date = pd.to_datetime(r["detachement"]).date() if pd.notna(r.get("detachement")) else None
            pay = pd.to_datetime(r["paiement"]).date() if pd.notna(r.get("paiement")) else None
            ligne.pay_date = date_paiement_plausible(pay, exo)
            ligne.scale_factor, ligne.scale_status, ligne.source, ligne.doc_url = f, r["statut_echelle"], r["source"], r["doc_url"]
            db.add(ligne)
        db.commit()


def nature_montant(t: str, exo: int, montant: float, ref_sika: float | None) -> str:
    """Le « montant net » de l'avis BRVM est souvent le BRUT. Nature (brut/net) déduite de la référence Sika (net) : montant égal à Sika à 1,5 %
    -> net ; montant × part nette égal à Sika à 3 % -> brut ; sans référence -> brut (cas général constaté), ce qui sera écarté si l'échelle
    ou le rendement ne se vérifient pas."""
    if ref_sika:
        if abs(montant - ref_sika) / ref_sika < 0.015:
            return "net"
        if abs(montant * part_nette(t, exo) - ref_sika) / ref_sika < 0.03:
            return "brut"
    return "brut"


def lignes_web(dossier: Path, sika: dict) -> list[dict]:
    """Lignes lues sur brvm.org (dividendes_esv.csv) et Richbourse (dividendes_richbourse.csv) par scripts.collecter_dividendes_web."""
    out = []
    f = dossier / "dividendes_esv.csv"
    if f.exists():
        for r in pd.read_csv(f).to_dict("records"):
            if not isinstance(r.get("ticker"), str) or r["montant"] > MAX_PAR_ACTION:
                continue
            exo = int(r["exercice"])
            nat = nature_montant(r["ticker"], exo, float(r["montant"]), sika.get(r["ticker"], {}).get(exo))
            out.append({"ticker": r["ticker"], "exercice": exo, "brut": r["montant"] if nat == "brut" else None, "net": r["montant"] if nat == "net" else None,
                        "detachement": r.get("detachement"), "paiement": r.get("paiement"), "source": "esv", "doc_url": r.get("pdf")})
    f = dossier / "dividendes_richbourse.csv"
    if f.exists():
        with SessionLocal() as db:
            par_code = {i.ticker.split(".")[0]: i.ticker for i in db.scalars(select(Instrument))}
        for r in pd.read_csv(f).to_dict("records"):
            t = par_code.get(r.get("code"))
            if t and r["net"] <= MAX_PAR_ACTION:
                out.append({"ticker": t, "exercice": int(r["exercice"]), "brut": None, "net": r["net"], "detachement": r.get("detachement"),
                            "paiement": r.get("paiement"), "source": "richbourse", "doc_url": "https://www.richbourse.com/common/dividende"})
    return out


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sortie", default="../data/raw/dividendes_extraits.csv")
    p.add_argument("--ecrire", action="store_true", help="écrit en base (table dividendes_verses) les lignes retenues ; sans cette option, rien n'est modifié")
    a = p.parse_args()
    lignes, inconnus, sans_montant = [], Counter(), Counter()
    with SessionLocal() as db:
        docs = list(db.scalars(select(Document).where(Document.doc_type.in_(list(TYPES_AG))).where(Document.text.ilike("%dividende%") | Document.text.ilike("%dividend%"))))
        sika = dividend_map(db, avec_documents=False)
    for d in docs:
        publie = d.published_at.date() if d.published_at else None
        titre = d.title or ""
        if d.doc_type == "avis" and re.search(r"calendrier de paiement|dividend payment schedule", titre, re.I):
            m = re.search(r"exercice[\s_-]*(20\d\d)", f"{titre} {d.url}", re.I) or re.search(r"schedule\s*-\s*(20\d\d)", titre, re.I)
            exo = int(m.group(1)) if m else (publie.year - 1 if publie else None)
            for r in parse_calendrier(d.text or "", exo):
                if r["montant"] > MAX_PAR_ACTION:
                    continue
                t = ticker_calendrier(r["cle"])
                if not t:
                    inconnus[r["cle"]] += 1
                    continue
                lignes.append({"ticker": t, "exercice": exo, "brut": r["montant"] if r["type_montant"] == "brut" else None,
                               "net": r["montant"] if r["type_montant"] == "net" else None, "detachement": r["detachement"], "paiement": r["paiement"],
                               "source": "calendrier", "doc_url": d.url})
            continue
        if not d.ticker:
            sans_montant[(d.doc_type, "sans ticker")] += 1
            continue
        r = parse_resolution(d.text or "", publie)
        if not r:
            sans_montant[(d.doc_type, "montant non reconnu")] += 1
            continue
        lignes.append({"ticker": d.ticker, "exercice": r["exercice"], "brut": r["brut"], "net": r["net"], "detachement": None, "paiement": r["paiement"],
                       "source": TYPES_AG[d.doc_type], "doc_url": d.url, "aucun": r["aucun"]})
    lignes += lignes_web(Path(a.sortie).parent, sika)
    retenu = meilleur_par_exercice(lignes)
    rows = []
    for (t, exo), l in sorted(retenu.items()):
        s = sika.get(t, {}).get(exo)
        net = l.get("net") if pd.notna(l.get("net")) else None
        net_est = net is None and l.get("brut") is not None
        if net_est:
            net = round(l["brut"] * part_nette(t, int(exo)), 2)
        diff = None if s is None or net is None else abs(net - s) / max(s, 1e-9)
        rows.append({"ticker": t, "exercice": exo, "brut": l.get("brut"), "net": l.get("net"), "detachement": l.get("detachement"), "paiement": l.get("paiement"),
                     "source": l["source"], "net_compare": net, "net_estime": net_est, "nb_documents": l["nb_documents"], "sika": s, "ecart_sika": None if diff is None else round(diff, 3), "doc_url": l["doc_url"]})
    df = pd.DataFrame(rows)
    if not df.empty:
        df = ajuster_echelle(df)
    Path(a.sortie).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.sortie, index=False)
    print(f"{len(docs)} documents examinés -> {len(df)} (titre, exercice) avec un dividende lu.")
    if not df.empty:
        print("Par source :", dict(Counter(df.source)))
        print("Par exercice :", dict(sorted(Counter(df.exercice.dropna().astype(int)).items())))
        deja = df.sika.notna()
        print(f"Déjà dans Sika : {int(deja.sum())} ; NOUVEAUX exercices (absents de Sika) : {int((~deja).sum())}")
        print("Échelle (facteur de fractionnement déduit de Sika) :", dict(Counter(df.statut_echelle)))
        for t, g in df[df.facteur.fillna(1) > 1].groupby("ticker"):
            print(f"   {t:<9} facteur {sorted(set(g.facteur.astype(int)))} sur exercices {sorted(g.exercice.astype(int))}")
        print(f"Sika donne le BRUT pour {int(df.sika_brut_apres_echelle.sum())} exercices (net des documents retenu à la place) :",
              sorted(set(df[df.sika_brut_apres_echelle].ticker)))
        conflits = df[(df.ecart_apres.notna()) & (df.ecart_apres > 0.03)]
        print(f"Désaccords restants après ajustement d'échelle : {len(conflits)}")
        for _, r in df[df.statut_echelle == "desaccord"].iterrows():
            print(f"   ÉCHELLE INCERTAINE {r.ticker:<9} {int(r.exercice)} : lu net={r.net_compare} ({r.source}) | Sika={r.sika}")
        for _, r in conflits.iterrows():
            print(f"   {r.ticker:<9} {int(r.exercice)} : lu net={r.net_compare} -> ajusté {r.net_ajuste} ({r.source}) | Sika={r.sika}")
        bizarres = df[(df.rendement_net_pct > 20) | (df.rendement_net_pct < 0.3)]
        print(f"Rendements net douteux (<0,3 % ou >20 % du cours au paiement) : {len(bizarres)}")
        for _, r in bizarres.iterrows():
            print(f"   {r.ticker:<9} {int(r.exercice)} : net ajusté {r.net_ajuste} ({r.statut_echelle}) rendement {r.rendement_net_pct} %")
        conflits = df[(df.ecart_sika.notna()) & (df.ecart_sika > 0.03)]
        print(f"Désaccords avec Sika (net comparé au net, écart > 3 %) : {len(conflits)} sur {int(deja.sum())}")
        r = (df.net_compare / df.sika).where(df.sika > 0)
        gros = df[(r > 5) | (r < 0.2)]
        print(f"   dont rapport ×5 ou plus (échelle différente, split ?) : {len(gros)} -> {sorted(set(gros.ticker))}")
        for _, r in conflits.head(0).iterrows():
            print(f"   {r.ticker:<9} {int(r.exercice)} : lu brut={r.brut} net={r.net_compare}{'*' if r.net_estime else ''} ({r.source}) | Sika={r.sika}")
    if inconnus:
        print("\nNoms du calendrier sans ticker connu (à ajouter à ALIAS) :", dict(inconnus))
    if sans_montant:
        print("\nDocuments sans dividende lu :", {f"{k[0]} / {k[1]}": v for k, v in sans_montant.items()})
    if not df.empty:
        ok, refus = [], Counter()
        for r in df.to_dict("records"):
            bon, raison = retenir(r)
            if bon:
                ok.append(r)
            else:
                refus[raison] += 1
        print(f"\nRetenus pour la base : {len(ok)} sur {len(df)}. Écartés : {dict(refus)}")
        if a.ecrire:
            ecrire(ok)
            print(f"{len(ok)} lignes écrites dans dividendes_verses (les montants Sika restent prioritaires dans la simulation).")
        else:
            print("Rien écrit (relancer avec --ecrire pour intégrer).")
    print(f"\nDétail : {Path(a.sortie).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
