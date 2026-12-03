"""Société cotée <-> ticker : repère les sociétés citées dans un texte (article, communiqué, avis...).

Principe de prudence : un alias trop générique (« Total », « Orange », « Bank of Africa », « Ecobank »,
« Société Générale ») désigne souvent le groupe et non la société cotée ; il n'est PAS retenu seul.
On exige le nom de la filiale cotée (« Orange Côte d'Ivoire », « BOA Sénégal »...) ou son code BRVM
(« SNTS », « SGBC » : sensible à la casse). Mieux vaut un titre non lié qu'un titre mal lié.
Les noms ont été saisis à la main : à vérifier contre la liste officielle de la BRVM (README).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

# ticker (sans suffixe pays) -> alias (écrits normalement ; la comparaison ignore casse et accents)
COMPANIES: dict[str, list[str]] = {
    "ABJC": ["Servair Abidjan", "Servair Abidjan CI", "Servair"],
    "BBGC": ["Bridge Bank Group Côte d'Ivoire", "Bridge Bank Group CI", "Bridge Bank Group"],
    "BICB": ["Banque Internationale pour le Commerce du Bénin", "BIIC", "BIIC BN", "BICB"],   # titre « BIIC BN » dans les avis BRVM
    "BICC": ["BICICI", "BICI CI", "BICI Côte d'Ivoire", "Banque Internationale pour le Commerce et l'Industrie de la Côte d'Ivoire"],
    "BNBC": ["Bernabé Côte d'Ivoire", "Bernabé CI", "Bernabé"],
    "BOAB": ["BOA Bénin", "Bank of Africa Bénin", "Bank of Africa Benin"],
    "BOABF": ["BOA Burkina", "Bank of Africa Burkina", "BOA Burkina Faso"],
    "BOAC": ["BOA Côte d'Ivoire", "BOA CI", "Bank of Africa Côte d'Ivoire", "Bank of Africa CI"],
    "BOAM": ["BOA Mali", "Bank of Africa Mali"],
    "BOAN": ["BOA Niger", "Bank of Africa Niger"],
    "BOAS": ["BOA Sénégal", "Bank of Africa Sénégal"],
    "CABC": ["Sicable", "Sicable CI", "Sicable Côte d'Ivoire"],
    "CBIBF": ["Coris Bank International", "Coris Bank"],
    "CFAC": ["CFAO Motors", "CFAO Motors CI", "CFAO CI", "CFAO Côte d'Ivoire"],
    "CIEC": ["Compagnie Ivoirienne d'Électricité", "CIE CI", "CIE Côte d'Ivoire"],
    "ECOC": ["Ecobank Côte d'Ivoire", "Ecobank CI"],
    "ETIT": ["Ecobank Transnational", "Ecobank Transnational Incorporated", "ETI TG"],
    "FTSC": ["Filtisac", "Filtisac CI"],
    "LNBB": ["Loterie Nationale du Bénin", "LNB Bénin"],
    "NEIC": ["NEI-CEDA", "NEI CEDA", "NEI CEDA CI", "Nouvelles Éditions Ivoiriennes"],
    "NSBC": ["NSIA Banque Côte d'Ivoire", "NSIA Banque CI", "NSIA Banque"],
    "NTLC": ["Nestlé Côte d'Ivoire", "Nestlé CI"],
    "ONTBF": ["Onatel", "Onatel BF"],
    "ORAC": ["Orange Côte d'Ivoire", "Orange CI"],
    "ORGT": ["Oragroup"],
    "PALC": ["PALMCI", "Palm CI", "Palm Côte d'Ivoire"],
    "PRSC": ["Tractafric Motors", "Tractafric Motors CI", "Tractafric"],
    "SAFC": ["SAFCA", "SAFCA CI", "Société Africaine de Crédit Automobile"],
    "SCRC": ["Sucrivoire", "Sucrerie Ivoirienne"],
    "SDCC": ["SODECI", "Société de Distribution d'Eau de la Côte d'Ivoire"],
    "SDSC": ["Africa Global Logistics", "Bolloré Transport & Logistics", "Bolloré Transport Logistics", "Bolloré Africa Logistics"],
    "SEMC": ["Eviosys Packaging", "Eviosys Packaging Siem", "Crown Siem", "SIEM CI"],
    "SGBC": ["SGBCI", "SGB CI", "Société Générale Côte d'Ivoire"],
    "SHEC": ["Vivo Energy Côte d'Ivoire", "Vivo Energy CI", "Shell Côte d'Ivoire"],
    "SIBC": ["Société Ivoirienne de Banque", "SIB CI"],
    "SICC": ["SICOR", "SICOR CI"],
    "SIVC": ["Erium", "Erium CI", "Air Liquide Côte d'Ivoire", "Air Liquide CI"],
    "SLBC": ["Solibra", "Solibra CI"],
    "SMBC": ["SMB CI", "Société Multinationale de Bitumes", "SMB Côte d'Ivoire"],
    "SNTS": ["Sonatel", "Société Nationale des Télécommunications du Sénégal"],
    "SOGC": ["SOGB", "Société des Caoutchoucs de Grand-Béréby", "Société des Caoutchoucs de Grand Béréby"],
    "SPHC": ["SAPH", "SAPH CI", "Société Africaine de Plantations d'Hévéas"],
    "STAC": ["Setao", "Setao CI", "Setao Côte d'Ivoire"],
    "STBC": ["SITAB", "Société Ivoirienne des Tabacs"],
    "TTLC": ["Total Côte d'Ivoire", "TotalEnergies Marketing Côte d'Ivoire", "Total CI"],
    "TTLS": ["Total Sénégal", "TotalEnergies Marketing Sénégal", "TotalEnergies Sénégal"],
    "UNLC": ["Unilever Côte d'Ivoire", "Unilever CI"],
    "UNXC": ["Uniwax", "Uniwax CI", "Uniwax Côte d'Ivoire"],
}
# Indices : liés sous un « ticker » d'indice (utile pour le sentiment de marché global)
INDICES: dict[str, list[str]] = {
    "BRVMC": ["BRVM Composite", "BRVM-C", "BRVMC"],
    "BRVM30": ["BRVM 30", "BRVM30"],
}
# Codes qui ne doivent être reconnus que tels quels, en majuscules (risque de faux positif en minuscules)
_CODE_MIN_LEN = 4


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower().replace("’", "'"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9']+", " ", t).strip()


def _build():
    pats, owners = [], {}
    for table in (COMPANIES, INDICES):
        for code, aliases in table.items():
            for a in aliases:
                n = normalize(a)
                if n:
                    owners.setdefault(n, set()).add(code)
    # Un alias partagé par deux tickers est ambigu : on l'écarte
    clean = {a: next(iter(c)) for a, c in owners.items() if len(c) == 1}
    # plus long d'abord : « bank of africa senegal » avant tout alias plus court qu'il contiendrait
    ordered = sorted(clean, key=len, reverse=True)
    rx = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(a) for a in ordered) + r")(?![a-z0-9])")
    return rx, clean


_ALIAS_RX, _ALIAS_OWNER = _build()
_CODES = {c for c in list(COMPANIES) + list(INDICES) if len(c) >= _CODE_MIN_LEN}
_CODE_RX = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(sorted(map(re.escape, _CODES), key=len, reverse=True)) + r")(?![A-Za-z0-9])")


def find_mentions(text: str | None) -> Counter:
    """Nombre de citations par code (sans suffixe pays) dans le texte."""
    out: Counter = Counter()
    if not text:
        return out
    for m in _ALIAS_RX.finditer(normalize(text)):
        out[_ALIAS_OWNER[m.group(1)]] += 1
    for m in _CODE_RX.finditer(text):       # code BRVM exact, en majuscules
        out[m.group(1)] += 1
    return out


def company_to_code(name: str | None) -> str | None:
    """Nom de société tel qu'écrit par Sika (souvent tronqué à 20 caractères : « BANK OF AFRICA SENEG »)."""
    if not name:
        return None
    n = normalize(name)
    if len(n) < 4:
        return None
    hits = {code for alias, code in _ALIAS_OWNER.items() if alias == n or (len(n) >= 8 and alias.startswith(n))}
    return next(iter(hits)) if len(hits) == 1 else None


def dominant(mentions: Counter, in_title: set[str] | None = None) -> str | None:
    """Titre principal du texte : le seul cité, ou celui cité au moins 2 fois plus que le suivant (titre = bonus)."""
    if not mentions:
        return None
    score = Counter({c: n + (3 if in_title and c in in_title else 0) for c, n in mentions.items()})
    ranked = score.most_common(2)
    if len(ranked) == 1 or ranked[0][1] >= 2 * ranked[1][1]:
        return ranked[0][0]
    return None
