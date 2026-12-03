"""Annuaires officiels de la BRVM (sociétés cotées, SGI, etc.) : nom, pays, coordonnées et logo de chaque acteur.

Les dix annuaires de brvm.org ont la même structure : une rangée `.views-row` par acteur, avec le drapeau du pays
(`styles/flag`), le logo (`styles/logo_intervenant`) et l'adresse. Ce module ne fait que lire le HTML ; le
téléchargement des images est dans scripts/collect_logos.py.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

BRVM = "https://www.brvm.org"

# (clé, libellé, chemin ou chemins) — l'ordre est celui de la page « Acteurs du marché ».
CATEGORIES = (
    # La page « Toutes » ignore ?page= côté serveur (toujours les 10 mêmes lignes) : on passe par les pages par pays,
    # dont la pagination fonctionne (Côte d'Ivoire : 4 pages).
    ("societes-cotees", "Sociétés cotées", tuple(f"/fr/pays-societes-cotees/{p}" for p in (
        "cote-divoire", "benin", "burkina-faso", "guinee-bissau", "mali", "niger", "senegal", "togo"))),
    ("emetteurs-obligations", "Émetteurs d'obligations", "/fr/emetteurs/emetteurs-d-obligations"),
    ("sgi", "SGI (courtiers)", "/fr/intervenants/sgi/tous"),
    ("sgo", "Sociétés de gestion d'OPCVM", "/fr/societes-de-gestion-d-opcvm"),
    ("conseils", "Conseils en investissements boursiers", "/fr/conseils-en-investissements-boursiers"),
    ("sgp", "Sociétés de gestion de patrimoine", "/fr/intervenants/sgp/tous"),
    ("conservateurs", "Banques teneurs de compte", "/fr/intervenants/conservateurs/tous"),
    ("apporteurs", "Apporteurs d'affaires et démarcheurs", "/fr/apporteurs-d-affaires/tous"),
    ("garants", "Garants", "/fr/autres-acteurs/garants"),
    ("notation", "Agences de notation", "/fr/autres-acteurs/agences-de-notation"),
)

# Pays de l'UEMOA : mot-clé trouvé dans le nom du fichier du drapeau (ou dans l'adresse) -> (code ISO, nom).
PAYS = (
    ("bissau", "GW", "Guinée-Bissau"), ("burkina", "BF", "Burkina Faso"), ("ivoire", "CI", "Côte d'Ivoire"),
    ("benin", "BJ", "Bénin"), ("senegal", "SN", "Sénégal"), ("niger", "NE", "Niger"), ("mali", "ML", "Mali"), ("togo", "TG", "Togo"),
)


# Villes -> pays, pour les fiches dont le drapeau manque (le pays est alors lu dans l'adresse).
VILLES = (("abidjan", "CI"), ("cocody", "CI"), ("yamoussoukro", "CI"), ("bouake", "CI"), ("cotonou", "BJ"), ("porto novo", "BJ"),
          ("ouagadougou", "BF"), ("bobo", "BF"), ("dakar", "SN"), ("bamako", "ML"), ("niamey", "NE"), ("lome", "TG"), ("bissau", "GW"))


def sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def slug(nom: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", sans_accents(nom).lower()).strip("-")[:80] or "sans-nom"


def pays_depuis(*textes: str) -> tuple[str | None, str | None]:
    """(code, nom) du premier pays reconnu dans les textes donnés (nom de fichier du drapeau, puis adresse)."""
    for t in textes:
        t = sans_accents(t or "").lower().replace("-", "").replace("_", "").replace("'", "")
        for mot, code, nom in PAYS:
            if mot in t:
                return code, nom
    for t in textes:
        t = sans_accents(t or "").lower()
        for ville, code in VILLES:
            if re.search(rf"\b{ville}\b", t):
                return code, next(n for _, c, n in PAYS if c == code)
    return None, None


def _texte(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else ""


def parse_annuaire(html: str, page_url: str) -> list[dict]:
    """Une entrée par acteur : nom, pays, logo (URL absolue sans paramètre), adresse, téléphone, site, page de détail."""
    soup, out = BeautifulSoup(html, "html.parser"), []
    for row in soup.select(".views-row"):
        champ = row.select_one(".field-content") or row
        titre = next((d for d in champ.find_all("div", recursive=False) if _texte(d) and "bloc_country" not in (d.get("class") or [])), None)
        nom = _texte(titre)
        if not nom:
            continue
        flag = row.select_one('img[src*="/styles/flag/"]')
        logo = row.select_one('img[src*="logo_intervenant"]') or next(
            (i for i in row.find_all("img") if "/styles/flag/" not in (i.get("src") or "")), None)
        adresse = " ".join(filter(None, (_texte(row.select_one(".adresse_sgi")), _texte(row.select_one(".bp")))))
        lien = row.select_one(".visuel_sgi a[href]") or row.select_one("a[href*='/emetteurs/']")
        code, pays = pays_depuis(flag.get("src", "").rsplit("/", 1)[-1] if flag else "", adresse)
        out.append({
            "nom": nom, "pays_code": code, "pays": pays,
            "logo_url": urljoin(page_url, logo["src"]).split("?")[0] if logo and logo.get("src") else None,
            "adresse": adresse or None, "telephone": _texte(row.select_one(".tel_sgi")) or None,
            "site": _texte(row.select_one(".site_sgi")) or None,
            "page": urljoin(page_url, lien["href"]) if lien else None,
        })
    return out


def extension(url: str) -> str:
    ext = urlparse(url).path.rsplit(".", 1)[-1].lower()
    return ext if ext in {"png", "jpg", "jpeg", "gif", "svg", "webp"} else "png"


# --- Rapprochement des noms de l'annuaire avec les titres / SGI du projet ---
_MOTS_VIDES = {"sa", "s", "a", "de", "du", "des", "la", "le", "l", "d", "et", "societe", "anonyme", "plc", "ltd", "group", "groupe",
               # noms de pays : le filtre par pays s'en charge, et ils créent de faux rapprochements (« Orange CI » ~ « Société Générale CI »)
               "cote", "ivoire", "burkina", "faso", "senegal", "mali", "niger", "togo", "benin", "bissau", "guinee", "uemoa"}


def normaliser(nom: str) -> str:
    t = sans_accents(nom).lower().replace("&", " et ")
    return " ".join(m for m in re.findall(r"[a-z0-9]+", t) if m not in _MOTS_VIDES)


_PETITS = {"de", "du", "des", "la", "le", "l", "d", "et", "en", "au", "aux"}


def acronyme(nom: str) -> str:
    """Initiales des mots significatifs : « Société Burkinabè d'Intermédiation Financière » -> « sbif »."""
    mots = [m for m in re.findall(r"[a-z0-9]+", sans_accents(re.sub(r"\(.*?\)", " ", nom)).lower()) if m not in _PETITS]
    return "".join(m[0] for m in mots) if len(mots) >= 3 else ""


def sigles(nom: str) -> set[str]:
    """Sigles d'un nom : initiales de ses mots significatifs, et mot seul entre parenthèses (« SBIF (Société Burkinabè… » -> {sbif})."""
    out = {acronyme(nom)}
    for m in re.findall(r"\(([^()]+)\)", nom):
        t = normaliser(m).split()
        if len(t) == 1:
            out.add(t[0])
        out.add(acronyme(m))                      # « (Société Burkinabè d'Intermédiation Financière) » -> sbif
    dehors = re.sub(r"\(.*?\)", " ", nom).strip()
    if " " not in dehors and dehors.isupper():    # « SBIF (…) » : le sigle est le mot hors parenthèses
        out.add(sans_accents(dehors).lower())
    return {x for x in out if len(x) >= 3}


def similarite(a: str, b: str) -> float:
    na, nb = normaliser(a), normaliser(b)
    if not na or not nb:
        return 0.0
    for x, y in ((a, nb), (b, na)):          # le sigle de l'un figure dans le nom de l'autre (« SBIF (Société… » / « SGI SBIF »)
        if sigles(x) & set(y.split()):
            return 0.9
    ta, tb = set(na.split()), set(nb.split())
    return max(difflib.SequenceMatcher(None, na, nb).ratio(), len(ta & tb) / min(len(ta), len(tb)) * 0.9)


def trouver_entite(designation: str, entites: list[dict]) -> dict | None:
    """Entité de l'annuaire désignée par un identifiant ou par un morceau de nom (accents/casse ignorés) ; None si ambigu ou absent."""
    brut = lambda t: " ".join(re.findall(r"[a-z0-9]+", sans_accents(t).lower()))   # noqa: E731 - ici les noms de pays comptent
    d = brut(designation)
    exact = [e for e in entites if e["id"] == designation]
    cand = exact or [e for e in entites if d and d in brut(e["nom"])]
    return cand[0] if len(cand) == 1 else None


def meilleur(nom: str, candidats: list[dict], pays_code: str | None = None) -> tuple[dict | None, float]:
    """Meilleur candidat (dict avec 'nom' et 'pays_code'), limité au même pays quand il est connu des deux côtés."""
    pool = [c for c in candidats if not (pays_code and c.get("pays_code") and c["pays_code"] != pays_code)]
    best, score = None, 0.0
    for c in pool:
        s = similarite(nom, c["nom"])
        if s > score:
            best, score = c, s
    return best, score
