"""Obligations cotées à la BRVM : référentiel, cotations du jour et avis de paiement des coupons.

Sources (site public brvm.org, pages Drupal) :
  - /fr/cours-obligations/{20|55|21}  tableau du jour : Obligations d'État / privées / régionales (~280 lignes)
  - /fr/taxonomy/term/119?page=N      « Paiement Coupon / Remb. Capital » : un avis PDF par échéance (~130 pages)

La colonne « date de maturité » du tableau est vide : taux et années sont lus dans le nom de l'emprunt.
Aucune valeur n'est devinée : ce qui n'est pas lisible reste None.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.brvm_docs import _DATE_FR, _MONTHS

log = logging.getLogger(__name__)
BRVM = "https://www.brvm.org"
LISTINGS = {"etat": f"{BRVM}/fr/cours-obligations/20", "prive": f"{BRVM}/fr/cours-obligations/55",
            "regional": f"{BRVM}/fr/cours-obligations/21"}
PAYMENTS = f"{BRVM}/fr/taxonomy/term/119"

_RATE = re.compile(r"(\d{1,2}(?:[.,]\d{1,3})?)\s*%")
_YEARS = re.compile(r"\b(19\d{2}|20\d{2})\s*-\s*(19\d{2}|20\d{2})\b")
_LAST = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*/\s*([\d\s .,]+)")
_DMY = re.compile(r"^\s*(\d{2})/(\d{2})/(\d{4})\s*$")
_CODE_IN_FILE = re.compile(r"_([a-z]{2,8}\.o\d+)\.pdf$", re.I)
_AVIS_NO = re.compile(r"avis_ndeg(\d+)", re.I)


def to_number(txt: str | None) -> float | None:
    """« 1 165,37 » -> 1165.37 ; vide ou illisible -> None."""
    if txt is None:
        return None
    t = re.sub(r"[\s ]", "", str(txt)).replace(",", ".")
    if not re.fullmatch(r"-?\d+(\.\d+)?", t):
        return None
    return float(t)


def parse_bond_name(name: str) -> dict:
    """« TPCI 5,65% 2022-2029 » -> taux 5.65, émission 2022, échéance 2029 (None si absent)."""
    rate = _RATE.search(name or "")
    yrs = _YEARS.search(name or "")
    return {
        "coupon_rate": float(rate.group(1).replace(",", ".")) if rate else None,
        "issue_year": int(yrs.group(1)) if yrs else None,
        "maturity_year": int(yrs.group(2)) if yrs else None,
    }


def parse_dmy(txt: str | None) -> date | None:
    m = _DMY.match(txt or "")
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def parse_fr_date(txt: str | None) -> date | None:
    """« 9 décembre 2026 » -> date."""
    m = _DATE_FR.search(txt or "")
    if not m:
        return None
    return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))


def issuer_from_code(code: str) -> str:
    return code.split(".")[0].upper()


def country_from_code(code: str) -> str | None:
    """Trésor public : TPCI, TPBF, TPSN... = « TP » + pays (2 lettres). Les autres émetteurs : pays inconnu."""
    iss = issuer_from_code(code)
    return iss[2:4] if len(iss) == 4 and iss.startswith("TP") else None


def parse_listing_html(html: str, category: str | None = None) -> list[dict]:
    """Tableau « Code obligation | Nom | Date émission | Date maturité | Cours | Coupon couru | Dernier paiement »."""
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict] = []
    for table in soup.find_all("table"):
        head = [th.get_text(" ", strip=True).lower() for th in table.find_all("th")]
        if not any("code obligation" in h for h in head):
            continue
        for tr in table.select("tbody tr"):
            c = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(c) < 7 or not c[0]:
                continue
            last = _LAST.search(c[6])
            out.append({
                "code": c[0].upper(), "name": c[1], "category": category,
                "issue_date_raw": c[2] or None, "maturity_raw": c[3] or None,
                "price_value": to_number(c[4]), "accrued_coupon": to_number(c[5]),
                "last_coupon_date": parse_dmy(f"{last.group(1)}/{last.group(2)}/{last.group(3)}") if last else None,
                "last_coupon_amount": to_number(last.group(4)) if last else None,
                **parse_bond_name(c[1]),
            })
    return out


def parse_payments_html(html: str) -> list[dict]:
    """Tableau « Emetteur | Obligation | Action | Date de paiement | Date ex-coupon | Avis »."""
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict] = []
    for tr in soup.select("table tbody tr"):
        a = tr.select_one('a[href*=".pdf"]')
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if not a or len(cells) < 5:
            continue
        url = urljoin(BRVM, a["href"])
        fname = url.rsplit("/", 1)[-1].lower()
        code = _CODE_IN_FILE.search(fname)
        no = _AVIS_NO.search(fname)
        period = ("semestriel" if "semestriel" in fname else "annuel" if "annuel" in fname
                  else "trimestriel" if "trimestriel" in fname else None)
        out.append({
            "bond_name": cells[1], "payment_date": parse_fr_date(cells[3]), "ex_coupon_date": parse_fr_date(cells[4]),
            "avis_url": url, "code": code.group(1).upper() if code else None,
            "avis_number": int(no.group(1)) if no else None, "periodicity": period,
            "pays_interest": "int" in fname, "repays_capital": "remb" in fname,
        })
    return out
