"""Annuaire des SGI (sociétés de gestion et d'intermédiation) et frais de bourse.

Données : fichier app/data/sgi.json (annuaire officiel de la BRVM + quelques grilles publiées). Les conditions chiffrées
ne sont publiques que pour une minorité de SGI : les autres sont affichées sans chiffre plutôt qu'inventées.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter

from app.schemas import SgiDirectory

router = APIRouter(tags=["SGI"])
DATA = Path(__file__).resolve().parent.parent / "data" / "sgi.json"


@lru_cache(maxsize=1)
def _load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


INDEX_LOGOS = Path(__file__).resolve().parents[2] / "frontend" / "public" / "logos" / "index.json"
SEUIL_DOUBLON = 0.72


def _annuaire() -> list[dict]:
    """Entrées « SGI » de l'annuaire officiel (index.json généré par scripts.collect_logos) ; [] si absent.
    Le pays manquant (drapeau absent sur le site) est lu dans l'adresse."""
    from app.collectors.logos import pays_depuis

    try:
        out = [e for e in json.loads(INDEX_LOGOS.read_text(encoding="utf-8")).get("entites", []) if e.get("categorie") == "sgi"]
    except (OSError, ValueError):
        return []
    for e in out:
        if not e.get("pays_code"):
            e["pays_code"], e["pays"] = pays_depuis(e.get("adresse") or "")
    return out


_BANAL = {"sgi", "sa", "securities", "capital", "finance", "finances", "west", "africa", "african", "africain", "bourse", "gestion", "intermediation",
          "investment", "financial", "services", "management", "corporation", "cie", "and", "for", "united", "international", "internationales"}


def _meme_sgi(a: str, b: str) -> bool:
    """Même SGI ? Il faut une forte ressemblance ET un mot distinctif en commun (sinon « Attijari Securities West Africa »
    passerait pour « Société Générale Capital Securities West Africa » : seuls les mots banals sont partagés)."""
    from app.collectors.logos import normaliser, sigles, similarite

    if similarite(a, b) < SEUIL_DOUBLON:
        return False
    mots = lambda t: {m for m in normaliser(t).split() if m not in _BANAL}   # noqa: E731
    return bool(mots(a) & mots(b)) or bool(sigles(a) & mots(b)) or bool(sigles(b) & mots(a)) or not (mots(a) and mots(b))


def _completer(data: dict) -> dict:
    """Ajoute les SGI de l'annuaire BRVM absentes de sgi.json (sans condition chiffrée : on n'invente rien).
    Une SGI de l'annuaire n'est un doublon que si une SGI connue du MÊME pays lui ressemble (« SGI Mali » n'est pas « SGI Bénin »),
    et l'annuaire peut lister deux fois la même SGI (même pays, même nom)."""
    from app.collectors.logos import PAYS

    noms_pays = dict((c, n) for _, c, n in PAYS)
    connus = [(s["name"], s.get("country") or "") for s in data["sgis"]]
    ajoutees: list[dict] = []
    for e in _annuaire():
        code = e.get("pays_code") or ""
        if any(_meme_sgi(e["nom"], n) and (not code or not c or c == code) for n, c in connus):
            continue
        connus.append((e["nom"], code))
        ajoutees.append({
            "id": 100 + len(ajoutees), "name": e["nom"].strip(), "country": code, "country_name": noms_pays.get(code, "Pays non précisé"),
            "address": e.get("adresse"), "phone": e.get("telephone"), "email": None, "website": e.get("site") or None,
            "conditions": None, "logo_id": e["id"],
        })
    return {**data, "sgis": data["sgis"] + ajoutees} if ajoutees else data


@router.get("/sgi", response_model=SgiDirectory)
def sgi_directory():
    return _completer(_load())
