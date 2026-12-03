"""Paiements de dividendes publiés par la BRVM (https://www.brvm.org/fr/esv/paiement-de-dividendes) et par Richbourse.

BRVM : un tableau paginé (10 avis par page, ?page=N à partir de 0) : émetteur, exercice, date de paiement, date ex-dividende,
« montant net » et lien vers l'avis PDF. ATTENTION : en comparant avec Richbourse, ce « net » est en fait le dividende BRUT pour
la plupart des sociétés ivoiriennes (SMB 800 contre 704 net = 800 × 0,88 ; SAPH 489 -> 430,32 ; SODECI 525 -> 462). On ne décide
donc pas ici : le script d'extraction compare à Sika et choisit brut ou net.
Richbourse : dividendes de l'année en cours, montant NET, date de détachement et de paiement, statut (Versé / Provisoire...).

Les colonnes sont repérées par leur intitulé, pas par leur position : un site qui réordonne ses colonnes ne casse rien.
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.nlp.dividendes import MOIS, nombre_fr, ticker_calendrier

ESV = "https://www.brvm.org/fr/esv/paiement-de-dividendes"
RICHBOURSE = "https://www.richbourse.com/common/dividende"


def _t(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def date_fr(s: str, annee_defaut: int | None = None) -> date | None:
    """« 27 octobre 2026 » -> date ; « 26 oct. » (avec année par défaut) -> date ; None si illisible."""
    m = re.search(r"(\d{1,2}|1er)\s+([A-Za-zéûÉ]+)\.?\s*(20\d\d)?", s or "")
    if not m:
        return None
    mois = next((n for k, n in MOIS.items() if k.startswith(m.group(2).lower()[:3]) and (len(m.group(2)) >= 3)), None)
    an = int(m.group(3)) if m.group(3) else annee_defaut
    if not mois or not an:
        return None
    try:
        return date(an, mois, 1 if m.group(1).startswith("1er") else int(m.group(1)))
    except ValueError:
        return None


def _colonnes(table) -> dict[str, int]:
    """{rôle: indice de colonne}, d'après l'intitulé ; la première colonne qui convient l'emporte et une colonne n'a qu'un rôle."""
    ligne = table.find("tr")
    entetes = [_t(c).lower() for c in ligne.find_all(["th", "td"])] if ligne else []
    roles = (("detachement", r"ex-?\s*dividende|d[ée]tachement"), ("exercice", r"exercice"), ("paiement", r"paiement"),
             ("montant", r"montant|dividende net"), ("statut", r"statut"), ("emetteur", r"[ée]metteur|soci[ée]t[ée]"))
    out: dict[str, int] = {}
    for i, e in enumerate(entetes):
        role = next((n for n, motif in roles if re.search(motif, e)), None)
        if role and role not in out:
            out[role] = i
    return out


# Colonne « Émetteur » du tableau BRVM -> ticker (les noms y sont stables depuis 2015, alors que ceux des PDF varient : « AVIS N 163 2020 DCBR DG
# DIVIDENDE EXERCICE 2019 … », « BOAB », « BICICI », « SG CI »…). « TOTAL » seul = TotalEnergies Marketing Côte d'Ivoire (le Sénégal est précisé).
EMETTEURS = {
    "BICI CI": "BICC.CI", "BANK OF AFRICA ML": "BOAM.ML", "BANK OF AFRICA BN": "BOAB.BJ", "BANK OF AFRICA NG": "BOAN.NE", "BANK OF AFRICA SN": "BOAS.SN",
    "BANK OF AFRICA CI": "BOAC.CI", "BANK OF AFRICA BF": "BOABF.BF", "LNB": "LNBB.BJ", "CORIS BANK INTERNATIONAL": "CBIBF.BF", "FILTISAC CI": "FTSC.CI",
    "TOTAL": "TTLC.CI", "TOTAL SENEGAL S.A.": "TTLS.SN", "TRACTAFRIC CI": "PRSC.CI", "ECOBANK CI": "ECOC.CI", "ECOBANK TG": "ETIT.TG", "SAPH CI": "SPHC.CI",
    "NESTLE CI": "NTLC.CI", "SITAB": "STBC.CI", "BOLLORE TRANSPORT & LOGISTICS": "SDSC.CI", "SONATEL": "SNTS.SN", "SODECI": "SDCC.CI",
    "CFAO MOTORS CI": "CFAC.CI", "ONATEL BF": "ONTBF.BF", "VIVO ENERGY CI": "SHEC.CI", "SICABLE": "CABC.CI", "CIE CI": "CIEC.CI", "NSBC": "NSBC.CI",
    "SGCI": "SGBC.CI", "SOGB": "SOGC.CI", "SIB": "SIBC.CI", "SERVAIR ABIDJAN CI": "ABJC.CI", "SMB": "SMBC.CI", "UNIWAX CI": "UNXC.CI",
    "ORAGROUP": "ORGT.TG", "SOLIBRA": "SLBC.CI", "PALM CI": "PALC.CI", "SUCRIVOIRE": "SCRC.CI", "BERNABE CI": "BNBC.CI", "CROWN SIEM CI": "SEMC.CI",
    "SOCIETE GENERALE CI": "SGBC.CI", "SGBCI": "SGBC.CI", "BOA BF": "BOABF.BF",
}
# Émetteurs de l'annuaire qui ne sont (ou ne sont plus) pas des titres suivis : ignorés sans bruit.
HORS_SUIVI = {"AIR LIQUIDE CI"}


def ticker_esv(emetteur: str | None, cle: str | None) -> str | None:
    """Ticker d'une ligne : colonne Émetteur d'abord, nom de l'avis à défaut. Si les deux désignent des titres différents (ligne mal étiquetée
    sur le site : émetteur « SODECI », avis « SUCRIVOIRE »), on ne choisit pas : None, la ligne est signalée et écartée."""
    e = re.sub(r"\s+", " ", (emetteur or "").upper().replace("’", "'")).strip()
    par_emetteur = EMETTEURS.get(e)
    par_avis = None
    for k in (cle or "", re.sub(r"\s+\d+$", "", cle or "")):
        par_avis = ticker_calendrier(k) if k else None
        if par_avis:
            break
    if not par_avis and re.search(r"CORIS BANK|CBI BF|CBIBF", (cle or "").upper()):
        par_avis = "CBIBF.BF"
    if par_emetteur and par_avis and par_emetteur != par_avis:
        return None
    return par_emetteur or par_avis


def cle_depuis_pdf(url: str) -> str | None:
    """…_-_paiement_de_dividendes_exo_2025_-_tractafric_motors_ci.pdf -> « TRACTAFRIC MOTORS CI » (le nom de l'avis porte le pays)."""
    fin = re.sub(r"\.pdf.*$", "", url.rsplit("/", 1)[-1], flags=re.I).split("_-_")[-1]
    return re.sub(r"[_\-\s]+", " ", fin).upper().strip() or None


def parse_esv(html: str, page_url: str = ESV) -> list[dict]:
    """Lignes du tableau des avis : emetteur, cle (nom d'avis), ticker, exercice, paiement, detachement, montant, pdf."""
    out = []
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        col = _colonnes(table)
        if not {"emetteur", "exercice", "paiement", "montant"} <= set(col):
            continue
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) <= max(col.values()):
                continue
            pdf = next((urljoin(page_url, a["href"]) for a in tr.find_all("a", href=True) if ".pdf" in a["href"].lower()), None)
            exo = re.search(r"20\d\d", _t(tds[col["exercice"]]))
            texte_montant = _t(tds[col["montant"]])
            montant = nombre_fr(re.sub(r"\s*F\s?CFA.*$", "", texte_montant, flags=re.I))
            cle = cle_depuis_pdf(pdf) if pdf else None
            if not exo or montant is None:
                continue
            out.append({"emetteur": _t(tds[col["emetteur"]]), "cle": cle, "ticker": ticker_esv(_t(tds[col["emetteur"]]), cle), "exercice": int(exo.group()),
                        "paiement": date_fr(_t(tds[col["paiement"]])), "detachement": date_fr(_t(tds[col["detachement"]])) if "detachement" in col else None,
                        "montant": montant, "pdf": pdf})
    return out


def parse_richbourse(html: str, annee: int) -> list[dict]:
    """Dividendes de l'année `annee` (versés cette année-là, donc exercice annee-1) : société, code, net, détachement, paiement, statut."""
    out = []
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        col = _colonnes(table)
        if not {"emetteur", "montant", "paiement"} <= set(col):
            continue
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) <= max(col.values()):
                continue
            nom = _t(tds[col["emetteur"]])
            code = re.search(r"\(([A-Z]{3,5})\)\s*$", nom) or re.search(r"\b([A-Z]{4})\b\s*$", nom)
            net = nombre_fr(_t(tds[col["montant"]]).replace("FCFA", "").strip())
            if net is None:
                continue
            out.append({"societe": nom, "code": code.group(1) if code else None, "net": net, "paiement": date_fr(_t(tds[col["paiement"]]), annee),
                        "detachement": date_fr(_t(tds[col["detachement"]]), annee) if "detachement" in col else None,
                        "statut": _t(tds[col["statut"]]) if "statut" in col else None, "exercice": annee - 1})
    return out
