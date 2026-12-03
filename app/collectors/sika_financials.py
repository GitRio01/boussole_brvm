"""Chiffres publiés par société : page « fiche société » de Sika Finance (https://www.sikafinance.com/marches/societe/SNTS.sn).

La page contient un tableau annuel (5 exercices) : Chiffre d'affaires, Croissance CA, Résultat net, Croissance RN,
BNPA, PER, Dividende. Montants en millions de FCFA, BNPA et dividende en FCFA par action. Pour les banques la première
ligne est le produit net bancaire (PNB). Les lignes « croissance » et « PER » sont ignorées : on les recalcule nous-mêmes
(le PER de Sika divise le cours *actuel* par le BNPA de chaque année, ce qui n'est pas un PER historique).

Le tableau est repéré par son contenu (une ligne d'en-tête d'années + des libellés connus), pas par un identifiant :
si le site change, la fonction renvoie une liste vide (jamais d'exception) et la collecte le signale.
"""
from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup

from app.scrapers.richbourse import parse_number

BASE = "https://www.sikafinance.com"

# libellé normalisé (sans accents, minuscules) -> (champ, étiquette du chiffre d'affaires)
REVENUE_LABELS = ("chiffre d'affaires", "chiffre d affaires", "produit net bancaire", "pnb", "produits d'exploitation")


def company_url(sika_ticker: str) -> str:
    """'SNTS.sn' -> https://www.sikafinance.com/marches/societe/SNTS.sn"""
    return f"{BASE}/marches/societe/{sika_ticker}"


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.replace("\xa0", " ").replace("’", "'"))
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip().lower()


def _field(label: str) -> tuple[str, str | None] | None:
    n = _norm(label)
    if "croissance" in n or n.startswith("per") or "variation" in n:
        return None
    if any(n.startswith(r) for r in REVENUE_LABELS):
        return "revenue", label.strip()
    if n.startswith("resultat net"):
        return "net_income", None
    if n.startswith("bnpa") or "benefice par action" in n or n.startswith("resultat par action"):
        return "eps", None
    if n.startswith("dividende") or n.startswith("dividend"):
        return "dividend_ps", None
    return None


def parse_financials(html: str) -> list[dict]:
    """-> [{year, revenue, revenue_label, net_income, eps, dividend_ps}], une ligne par exercice, du plus ancien au plus récent."""
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        grid = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
        header = next(((i, row) for i, row in enumerate(grid)
                       if sum(bool(re.fullmatch(r"(19|20)\d{2}", c.strip())) for c in row) >= 2), None)
        if header is None:
            continue
        i0, head = header
        cols = {j: int(c) for j, c in enumerate(head) if re.fullmatch(r"(19|20)\d{2}", c.strip())}
        by_year: dict[int, dict] = {}
        for row in grid[i0 + 1:]:
            if not row or (found := _field(row[0])) is None:
                continue
            field, label = found
            for j, year in cols.items():
                # certaines pages décalent les colonnes d'une case (libellé dans la 1re colonne de l'en-tête)
                k = j if len(row) == len(head) else j - (len(head) - len(row))
                value = parse_number(row[k]) if 0 <= k < len(row) and row[k].strip() else None
                rec = by_year.setdefault(year, {"year": year, "revenue": None, "revenue_label": None,
                                                "net_income": None, "eps": None, "dividend_ps": None})
                if value is not None and rec[field] is None:   # première ligne reconnue gagne
                    rec[field] = value
                    if label:
                        rec["revenue_label"] = label
        out = [r for _, r in sorted(by_year.items()) if any(r[f] is not None for f in ("revenue", "net_income", "eps", "dividend_ps"))]
        if out:
            return out
    return []
