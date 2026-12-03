"""Extraction des séries chiffrées des PDF de la BCEAO (texte natif, vérifié sur de vrais PDF).

1. « TAUX DIRECTEURS DE LA BCEAO ET TAUX DU MARCHE MONETAIRE » : une ligne par date de modification
   (taux de guichet de prêt marginal, taux minimum de soumission, taux marginal des injections),
   et une ligne par mois (taux moyen mensuel du marché monétaire, TMM).
2. « EVOLUTION DES OPERATIONS SUR LE MARCHE INTERBANCAIRE » : une ligne par semaine, 8 maturités
   (un jour à douze mois) avec montant (millions FCFA) et taux moyen.
Chaque ligne qui ne se lit pas comme prévu est ignorée et comptée dans `skipped` (jamais de valeur devinée).
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date

MONTHS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
_MONTH_RX = "|".join(MONTHS)
MATURITIES = ["1j", "1s", "2s", "1m", "3m", "6m", "9m", "12m"]   # un jour, une semaine, deux semaines, un mois, 3, 6, 9, 12 mois


@dataclass
class Parsed:
    rows: list[dict] = field(default_factory=list)
    skipped: int = 0
    skip_details: list = field(default_factory=list)   # (raison, début de la ligne) : pour comprendre les lignes ignorées


def kind_of(text: str) -> str | None:
    t = text.upper()
    if "TAUX DIRECTEURS DE LA BCEAO" in t and "MARCHE MONETAIRE" in t:
        return "taux_directeurs"
    if "OPERATIONS SUR LE MARCHE INTERBANCAIRE" in t:
        return "interbancaire"
    return None


def _num(s: str) -> float:
    return float(s.replace("*", "").replace(" ", "").replace(",", "."))


def _obs(series, obs_date, value, unit="%", start=None) -> dict:
    return {"series": series, "obs_date": obs_date, "period_start": start, "value": value, "unit": unit}


# ------------------------------------------------------------------ taux directeurs
_ROW_DAY = re.compile(rf"^(\d{{1,2}}) ({_MONTH_RX}) (20\d{{2}})((?:\s+\*?\d+,\d{{4}}){{3,4}})\s*$", re.I)
_ROW_MONTH = re.compile(rf"^({_MONTH_RX}) (20\d{{2}})\s+(\d+,\d{{4}})\s*$", re.I)


def parse_taux_directeurs(text: str) -> Parsed:
    out = Parsed()
    for line in text.splitlines():
        line = line.strip()
        m = _ROW_DAY.match(line)
        if m:
            nums = [_num(x) for x in m.group(4).split()]
            d = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
            out.rows += [_obs("bceao_taux_pret_marginal", d, nums[0]), _obs("bceao_taux_min_soumission", d, nums[1]),
                         _obs("bceao_taux_marginal_injection", d, nums[2])]
            if len(nums) == 4:
                out.rows.append(_obs("bceao_taux_marginal_reprise", d, nums[3]))
            continue
        m = _ROW_MONTH.match(line)
        if m:
            y, mo = int(m.group(2)), MONTHS[m.group(1).lower()]
            out.rows.append(_obs("bceao_tmm_mensuel", date(y, mo, calendar.monthrange(y, mo)[1]), _num(m.group(3))))
    return out


# ------------------------------------------------------------------ interbancaire
_ROW_WEEK = re.compile(r"^(\d{2})/(\d{2})/(\d{4}) AU (\d{2})/(\d{2})/(\d{4})\s+(.*)$")
# Le PDF sépare les milliers par une espace fine insécable (U+202F) et les valeurs par une espace normale :
# aucune ambiguïté. Repli sur l'espace normale (PDF d'une autre année) avec contrôle par la somme des montants.
_PAIR_NB = re.compile(r"(\d{1,3}(?:[\u202f\u00a0]\d{3})*) (\d{1,3},\d{2})%")
_PAIR_SP = re.compile(r"(\d{1,3}(?: \d{3})*) (\d{1,3},\d{2})%")
_PAIR_CM = re.compile(r"(\d{1,3}(?:,\d{3})*) (\d{1,3}\.\d{2})%")
_INT = re.compile(r"\d+")


def _split_all(tokens: list[str], n: int) -> list[list[int]]:
    """Toutes les façons de lire `tokens` comme n entiers écrits avec espaces de milliers (« 407 509 1 109 865 »)."""
    sols: list[list[int]] = []

    def rec(i, acc):
        if len(acc) == n:
            if i == len(tokens):
                sols.append(acc[:])
            return
        if i >= len(tokens) or not tokens[i].isdigit() or len(tokens[i]) > 3:
            return
        val = tokens[i]
        rec(i + 1, acc + [int(val)])
        j = i + 1
        while j < len(tokens) and tokens[j].isdigit() and len(tokens[j]) == 3:
            val += tokens[j]
            rec(j + 1, acc + [int(val)])
            j += 1

    rec(0, [])
    return sols


def _split_numbers(tokens: list[str], n: int) -> list[int] | None:
    """Comme _split_all, mais None si la lecture est ambiguë ou impossible."""
    sols = _split_all(tokens, n)
    return sols[0] if len(sols) == 1 else None


def _read_tail(tokens: list[str], expected_total: int, fmt: str) -> tuple[int, int | None] | None:
    """Les trois derniers chiffres d'une ligne : total des montants, (colonne non utilisée), encours.

    Le total doit être la somme des montants lus : c'est le contrôle de validité. L'encours n'est rendu que si sa
    lecture est sans ambiguïté (« 491 640 762 534 » peut être 2 nombres de deux façons) ; sinon None.
    Des « 0 » en tête sont des cases vides de maturités. Retourne None si le total ne se retrouve pas.
    """
    clean = lambda x: int(re.sub(r"[\u202f\u00a0 ,]", "", x))  # noqa: E731
    for skip in range(0, 4):
        toks = tokens[skip:]
        if skip and any(t != "0" for t in tokens[:skip]):
            break
        if fmt in ("nb", "cm"):
            try:
                vals = [clean(t) for t in toks]
            except ValueError:
                continue
            if len(vals) == 3 and vals[0] == expected_total:
                return vals[0], vals[2]
            continue
        cands = _split_all(toks, 3)
        ok = [c for c in cands if c[0] == expected_total]
        if ok:
            encours = {c[2] for c in ok}
            return expected_total, (ok[0][2] if len(ok) == 1 or len(encours) == 1 else None)
    return None


def parse_interbancaire(text: str) -> Parsed:
    out = Parsed()
    for line in text.splitlines():
        m = _ROW_WEEK.match(line.strip())
        if not m:
            continue
        start = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        end = date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
        rest = m.group(7)
        if re.search(r"\d\.\d{2}%", rest):       # PDF 2024 : milliers « 78,700 », décimales « 5.71% »
            fmt, rx = "cm", _PAIR_CM
        elif re.search(r"[\u202f\u00a0]", rest):  # espace fine insécable : aucune ambiguïté
            fmt, rx = "nb", _PAIR_NB
        else:
            fmt, rx = "sp", _PAIR_SP
        found = list(rx.finditer(rest))
        if not 1 <= len(found) <= 8:
            out.skipped += 1
            only_rates = not found and re.fullmatch(r"(?:\d{1,3}[.,]\d{2}%?\s*)+", rest.strip())
            reason = ("taux seuls, sans montants (colonnes non identifiables : ignoré)" if only_rates
                      else "aucun couple montant/taux" if not found else "plus de 8 couples")
            out.skip_details.append((reason, line.strip()[:300]))
            continue
        partial = len(found) < 8   # semaine sans opération sur certaines maturités : colonnes non identifiables
        clean = lambda x: int(re.sub(r"[\u202f\u00a0 ,]", "", x))  # noqa: E731
        amounts = [clean(f.group(1)) for f in found]
        rates = [float(f.group(2).replace(",", ".")) for f in found]
        tail_tokens = ["0" if t in ("-", "–", "—") else t for t in rest[found[-1].end():].split(" ") if t]
        while tail_tokens and re.fullmatch(r"\d{1,3}[.,]\d{2}%", tail_tokens[0]):
            tail_tokens.pop(0)   # taux sans montant (« 0,00% ») : case de maturité vide, sans effet sur le total
        tail = _read_tail(tail_tokens, sum(amounts), fmt)
        if tail is None:
            out.skipped += 1
            out.skip_details.append(("total ≠ somme des montants ou illisible", line.strip()[:300]))
            continue
        total, encours = tail
        if not partial:   # maturité par maturité seulement si les 8 colonnes sont présentes (sinon on ne devine pas laquelle)
            for mat, a, r in zip(MATURITIES, amounts, rates):
                out.rows.append(_obs(f"interbancaire_montant_{mat}", end, a, "M FCFA", start))
                if a > 0:
                    out.rows.append(_obs(f"interbancaire_taux_{mat}", end, r, "%", start))
        out.rows.append(_obs("interbancaire_montant_total", end, total, "M FCFA", start))
        if encours is not None:
            out.rows.append(_obs("interbancaire_encours", end, encours, "M FCFA", start))
        if total > 0:
            wavg = sum(a * r for a, r in zip(amounts, rates) if a > 0) / total
            out.rows.append(_obs("interbancaire_taux_moyen_pondere", end, round(wavg, 4), "%", start))
    return out


def parse_text(text: str) -> tuple[str | None, Parsed]:
    """Reconnaît le type de document puis l'analyse. (None, vide) si le texte n'est pas connu."""
    kind = kind_of(text)
    if kind == "taux_directeurs":
        return kind, parse_taux_directeurs(text)
    if kind == "interbancaire":
        return kind, parse_interbancaire(text)
    return None, Parsed()
