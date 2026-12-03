"""Classification sectorielle des sociétés cotées : les sept secteurs de la BRVM (indices sectoriels en vigueur depuis janvier 2025).

Table saisie d'après une liste publique (erooamba.com, 2026) : à vérifier contre la composition officielle publiée sur brvm.org.
"""
from __future__ import annotations

SECTORS = ["Services financiers", "Télécommunications", "Consommation de base", "Énergie",
           "Consommation discrétionnaire", "Services publics", "Industriels"]

_BY_SECTOR = {
    "Services financiers": "SGBC ETIT CBIBF ECOC SIBC BICC NSBC BICB BOAC BBGC BOAB BOABF BOAS ORGT BOAM BOAN SAFC",
    "Télécommunications": "SNTS ORAC ONTBF",
    "Consommation de base": "SLBC UNLC STBC NTLC SOGC SPHC PALC SCRC SICC",
    "Énergie": "TTLC SHEC SMBC TTLS",
    "Consommation discrétionnaire": "CFAC LNBB UNXC PRSC ABJC NEIC BNBC",
    "Services publics": "CIEC SDCC",
    "Industriels": "SDSC SEMC STAC FTSC CABC SIVC",
}
SECTOR_OF: dict[str, str] = {code: sector for sector, codes in _BY_SECTOR.items() for code in codes.split()}


def sector_of(code: str | None) -> str | None:
    """Secteur d'un titre d'après son code BRVM (sans suffixe pays) ; None pour un indice ou un titre inconnu."""
    return SECTOR_OF.get((code or "").upper())
