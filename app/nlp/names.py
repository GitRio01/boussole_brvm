"""Noms complets des sociétés cotées (affichage). Saisis à la main : à vérifier contre la liste officielle de la BRVM.

Un nom renseigné dans la colonne `instruments_financiers.name` l'emporte sur cette table (voir `full_name`).
"""
from __future__ import annotations

FULL_NAMES: dict[str, str] = {
    "ABJC": "Servair Abidjan Côte d'Ivoire",
    "BBGC": "Bridge Bank Group Côte d'Ivoire",
    "BICB": "Banque Internationale pour l'Industrie et le Commerce du Bénin",
    "BICC": "BICICI — Banque Internationale pour le Commerce et l'Industrie de la Côte d'Ivoire",
    "BNBC": "Bernabé Côte d'Ivoire",
    "BOAB": "Bank of Africa Bénin",
    "BOABF": "Bank of Africa Burkina Faso",
    "BOAC": "Bank of Africa Côte d'Ivoire",
    "BOAM": "Bank of Africa Mali",
    "BOAN": "Bank of Africa Niger",
    "BOAS": "Bank of Africa Sénégal",
    "CABC": "Sicable Côte d'Ivoire",
    "CBIBF": "Coris Bank International Burkina Faso",
    "CFAC": "CFAO Motors Côte d'Ivoire",
    "CIEC": "Compagnie Ivoirienne d'Électricité (CIE)",
    "ECOC": "Ecobank Côte d'Ivoire",
    "ETIT": "Ecobank Transnational Incorporated",
    "FTSC": "Filtisac Côte d'Ivoire",
    "LNBB": "Loterie Nationale du Bénin",
    "NEIC": "NEI-CEDA Côte d'Ivoire",
    "NSBC": "NSIA Banque Côte d'Ivoire",
    "NTLC": "Nestlé Côte d'Ivoire",
    "ONTBF": "Onatel Burkina Faso",
    "ORAC": "Orange Côte d'Ivoire",
    "ORGT": "Oragroup Togo",
    "PALC": "PALMCI — Palm Côte d'Ivoire",
    "PRSC": "Tractafric Motors Côte d'Ivoire",
    "SAFC": "SAFCA — Société Africaine de Crédit Automobile",
    "SCRC": "Sucrivoire Côte d'Ivoire",
    "SDCC": "SODECI — Société de Distribution d'Eau de la Côte d'Ivoire",
    "SDSC": "Africa Global Logistics Côte d'Ivoire",
    "SEMC": "Eviosys Packaging Siem Côte d'Ivoire",
    "SGBC": "Société Générale Côte d'Ivoire",
    "SHEC": "Vivo Energy Côte d'Ivoire",
    "SIBC": "Société Ivoirienne de Banque",
    "SICC": "SICOR Côte d'Ivoire",
    "SIVC": "Erium Côte d'Ivoire",
    "SLBC": "Solibra Côte d'Ivoire",
    "SMBC": "SMB Côte d'Ivoire — Société Multinationale de Bitumes",
    "SNTS": "Sonatel Sénégal",
    "SOGC": "SOGB — Société des Caoutchoucs de Grand-Béréby",
    "SPHC": "SAPH — Société Africaine de Plantations d'Hévéas",
    "STAC": "Setao Côte d'Ivoire",
    "STBC": "SITAB — Société Ivoirienne des Tabacs",
    "TTLC": "TotalEnergies Marketing Côte d'Ivoire",
    "TTLS": "TotalEnergies Marketing Sénégal",
    "UNLC": "Unilever Côte d'Ivoire",
    "UNXC": "Uniwax Côte d'Ivoire",
    "BRVMC": "BRVM Composite",
    "BRVM30": "BRVM 30",
    "BRVMPR": "BRVM Prestige",
}


def full_name(code: str | None, stored: str | None = None) -> str | None:
    """Nom enregistré en base s'il existe, sinon celui de la table ; None si inconnu (l'interface affiche alors le ticker)."""
    return (stored or "").strip() or FULL_NAMES.get((code or "").upper())
