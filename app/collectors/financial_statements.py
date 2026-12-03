"""Bilan résumé lu dans les états financiers PDF de la BRVM : total actif, capitaux propres, dettes financières,
trésorerie, résultat net, pour l'exercice N et pour N-1 (les états publient deux colonnes).

Deux difficultés propres à ces PDF, traitées ici :
  1. Les colonnes de chiffres. Dans le texte brut, « 146 852 084 757 123 092 041 899 » est illisible (deux nombres collés).
     `extract_layout_text` relit le PDF avec les coordonnées des mots (PyMuPDF) et sépare les colonnes par « ¦ ».
     Sans ce séparateur (texte brut déjà en base), on retombe sur une coupure par équilibre des groupes de chiffres,
     signalée dans `warnings`.
  2. Des libellés variables (SYSCOHADA, IFRS, plan comptable bancaire), parfois précédés d'un code de référence
     (« BZ TOTAL ACTIF »). Les libellés sont repérés par motifs ; rien n'est inventé : un champ introuvable reste vide.

Ce module ne touche pas la base. Les montants sortent en millions de FCFA.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter

SEP = "¦"
FIELDS = ("total_assets", "equity", "financial_debt", "cash_assets", "cash_liabilities", "net_income")
TOTAL_ASSETS_RANGE_M = (500.0, 2e7)   # millions de FCFA : de 500 M (un petit émetteur) à 20 000 Mds (plausible pour un groupe)

# code de référence SYSCOHADA ou numéro de ligne avant le libellé (« bz total actif », « 9 capitaux propres »), jusqu'à 2 jetons courts
_REF = r"(?:(?!dont\b|sous\b|net\b)[a-z0-9]{1,4}[ .\-|\[\]]+){0,2}"
RULES: dict[str, list[tuple[int, re.Pattern]]] = {
    "total_assets": [(2, re.compile(rf"^{_REF}total (?:general |de l' ?)?actif\b(?! (?:immobilise|circulant|net|courant|non|financier))"))],
    "equity": [(3, re.compile(rf"^{_REF}total (?:des )?capitaux propres")),
               (2, re.compile(rf"^{_REF}capitaux propres(?! (?:negatifs|part))")),
               (1, re.compile(rf"^{_REF}fonds propres"))],
    "financial_debt": [(3, re.compile(rf"^{_REF}total dettes financieres")),
                       (2, re.compile(rf"^{_REF}dettes financieres"))],
    "cash_assets": [(2, re.compile(rf"^{_REF}(?:total )?tresorerie[ -]actif"))],
    "cash_liabilities": [(2, re.compile(rf"^{_REF}(?:total )?tresorerie[ -]passif"))],
    "net_income": [(3, re.compile(rf"^{_REF}resultat net(?! (?:par|avant|des activites))")),
                   (1, re.compile(rf"^{_REF}resultat de l'exercice"))],
}
_TOTAL_PASSIF = re.compile(rf"^{_REF}total (?:general |du |de )?passif\b(?! (?:circulant|immobilise|courant|non|exigible|stable|financier))")
_FALLBACK_LABELS = {
    "pc": re.compile(rf"^{_REF}(?:total )?passif circulant\b"),
    "df": re.compile(rf"^{_REF}(?:total )?dettes financieres et ressources assimilees"),
    "tp": re.compile(rf"^{_REF}(?:total )?tresorerie ?-? ?passif\b"),
    "gt": re.compile(rf"^{_REF}total general$"),
    "bt": re.compile(r"^total$"),            # « TOTAL ¦ x ¦ y » sans libellé (actif et passif se répètent)
}
_BANK_EQUITY_PARTS = {
    "cap": re.compile(rf"^{_REF}capital(?: ou dotation| social)?(?: \(.*\))?$"),
    "prm": re.compile(rf"^{_REF}primes (?:liees au capital|d'emission)(?: social)?$"),
    "res": re.compile(rf"^{_REF}reserves(?: \(.*\))?$"),
    "eca": re.compile(rf"^{_REF}ecarts? de reevaluation$"),
    "rep": re.compile(rf"^{_REF}report a nouveau(?: \(.*\))?$"),
    "rn": re.compile(rf"^{_REF}resultat (?:de l'exercice|net)(?: \(.*\))?$"),
}
# bilan « actif | passif » sur deux colonnes sans ligne « total capitaux propres » : on additionne les postes de capitaux propres
# et on n'accepte la somme que si le passif boucle avec le total actif (voir parse_statement)
_TWO_COL_EQUITY = {
    "cap": re.compile(rf"^{_REF}capital(?: social| souscrit| ou dotation)?$"),
    "pr": re.compile(rf"^{_REF}primes? (?:et|&) reserves$"),
    "prm": re.compile(rf"^{_REF}primes? (?:de |d')?(?:fusion|emission|apport|liees au capital)(?: social)?$"),
    "res": re.compile(rf"^{_REF}reserves$"),
    "rl": re.compile(rf"^{_REF}reserves? legales?$"),
    "rlib": re.compile(rf"^{_REF}reserves? (?:libres?|facultatives?|generales?|statutaires?|contractuelles?)$"),
    "eca": re.compile(rf"^{_REF}ecarts? de reevaluation$"),
    "rep": re.compile(rf"^{_REF}report a nouveau$"),
    "rn": re.compile(rf"^{_REF}resultat (?:net )?(?:de l'exercice|net)(?: de l'exercice)?$"),
    "aut": re.compile(rf"^{_REF}autres capitaux propres$"),
    "sub": re.compile(rf"^{_REF}subventions? d'investissement$"),
}
_TWO_COL_OTHER = {
    "df": re.compile(rf"^{_REF}dettes financieres(?: et ressources assimilees)?$"),
    "adf": re.compile(rf"^{_REF}autres dettes financieres$"),
    "emp": re.compile(rf"^{_REF}emprunts?(?: et dettes financieres)?$"),
    "prov": re.compile(rf"^{_REF}provisions? (?:financieres |reglementees )?(?:et |pour )?risques(?: et charges)?$"),
    "pc": re.compile(rf"^{_REF}(?:pass[il][ft] circulant|dettes d'exploitation|dettes circulantes)$"),
    "tp": re.compile(rf"^{_REF}tresorerie ?-? ?passif$"),
}
_BANK_MARKER = re.compile(r"produit net bancaire|operations avec la clientele|banque centrale|interbancaires?|exploitation bancaire|risques bancaires")
_PASSIF_ET_CP = re.compile(r"total (?:du |de )?passif et (?:des )?capitaux propres|total general passif")
_INTERIM = re.compile(r"semestr|trimestr|situation intermediaire|\b(?:t[1-4]|s[12])\b|1er |2eme |3eme |4eme ")
_YEAR_TITLE = re.compile(r"exercice\s+(?:clos\s+)?(?:le\s+)?(?:31\s+decembre\s+)?(20\d{2})")
_YEAR_DEC = re.compile(r"31 decembre (20\d{2})")


# ----------------------------------------------------------------------------------------------- extraction PDF
def extract_layout_text(data: bytes) -> str:
    """Texte du PDF avec les colonnes séparées par « ¦ » (mots + coordonnées, PyMuPDF). Chaîne vide si illisible/absent."""
    try:
        import pymupdf as fitz
    except ImportError:  # pragma: no cover
        try:
            import fitz  # type: ignore
        except ImportError:
            return ""
    try:
        fitz.TOOLS.mupdf_display_errors(False)   # « too many kids in page tree » & co : PDF mal formés, MuPDF les répare seul
        fitz.TOOLS.mupdf_display_warnings(False)
    except Exception:  # noqa: BLE001
        pass
    try:
        doc = fitz.open(stream=io.BytesIO(data).read(), filetype="pdf")
    except Exception:  # noqa: BLE001
        return ""
    out: list[str] = []
    for page in doc:
        words = page.get_text("words")          # (x0, y0, x1, y1, mot, bloc, ligne, n°)
        rows: list[list[tuple]] = []
        for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
            yc = (w[1] + w[3]) / 2
            if rows and abs(rows[-1][0][1] / 2 + rows[-1][0][3] / 2 - yc) <= 2.5:
                rows[-1].append(w)
            else:
                rows.append([w])
        for row in rows:
            row.sort(key=lambda w: w[0])
            parts = [row[0][4]]
            for prev, cur in zip(row, row[1:]):
                height = max(prev[3] - prev[1], 6.0)
                parts.append(f" {SEP} " if cur[0] - prev[2] > 0.9 * height else " ")
                parts.append(cur[4])
            out.append("".join(parts))
    return "\n".join(out)


# --------------------------------------------------------------------------------------------------- nombres
def _norm(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower().replace("’", "'").replace("\xa0", " ").replace("\u202f", " "))
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


_CELL_NUM = re.compile(r"^\(?\s*-?\s*\d[\d \u00a0\u202f.]*\s*\)?$")
_CELL_DEC = re.compile(r"^\(?\s*-?\s*(\d[\d \u00a0\u202f]*),(\d{1,2})\s*\)?$")       # « 2 309,1 » ; « (10,8) » (milliards avec décimales)
_CELL_THOUSANDS = re.compile(r"^\(?\s*-?\s*\d{1,3}(?:,\d{3})+\s*\)?$")                     # « 63,120 » = 63 120


def _parse_cell(cell: str) -> float | None:
    c = cell.strip()
    neg = c.startswith("(") or c.lstrip("(").lstrip().startswith("-")
    if (m := _CELL_DEC.match(c)):
        return (-1.0 if neg else 1.0) * float(re.sub(r"\D", "", m.group(1)) + "." + m.group(2))
    if _CELL_THOUSANDS.match(c):
        return (-1.0 if neg else 1.0) * float(re.sub(r"\D", "", c))
    if not _CELL_NUM.match(c):
        return None
    digits = re.sub(r"\D", "", c)
    return None if not digits else (-1.0 if neg else 1.0) * float(digits)


_GLUED = re.compile(r"^\s*(-?\d[\d ]*)\s+([^\W\d_].*[^\W\d_].*)$")


def _segments(line: str) -> list[tuple[str, str]]:
    """Une ligne « Immobilisations ¦ 9 214 ¦ 8 083 ¦ Capitaux propres ¦ 32 815 ¦ 39 878 » (actif à gauche, passif à droite)
    contient deux postes : on les lit séparément. -> [(libellé normalisé, texte du poste)]."""
    out, label, nums = [], [], []
    cells: list[str] = []
    for cell in line.split(SEP):
        # « 780 515 TOTAL PASSIF » : chiffres du poste de gauche collés au libellé du poste de droite
        m = _GLUED.match(cell) if cells else None
        if m and _parse_cell(m.group(1)) is not None:
            cells += [m.group(1), m.group(2)]
        else:
            cells.append(cell)
    for cell in cells:
        if _parse_cell(cell) is not None:
            nums.append(cell)
        elif sum(ch.isalpha() for ch in cell) >= 2:
            if nums and label:          # un libellé après des chiffres : nouveau poste
                out.append((_norm(" ".join(label)), SEP.join(label + nums)))
                label, nums = [], []
            label.append(cell)
        elif cell.strip():
            nums.append(cell)            # « 12,8% », « - » : ignorés par le calcul des valeurs, utiles pour repérer l'année la plus ancienne
    if label or nums:
        out.append((_norm(" ".join(label)), SEP.join(label + nums)))
    return out


def _split_run(groups: list[str]) -> tuple[list[float], bool]:
    """Texte brut sans séparateur de colonnes : « 146 852 084 757 123 092 041 899 ». Un nombre a au plus 5 groupes ;
    au-delà il y en a forcément deux, coupés au plus près de l'équilibre (un groupe ne peut pas commencer par 0)."""
    g = len(groups)
    if g <= 5:
        return [float("".join(groups))], False
    for a in sorted(range(2, g - 1), key=lambda k: (abs(g - 2 * k), -k)):
        if not groups[a].startswith("0"):
            return [float("".join(groups[:a])), float("".join(groups[a:]))], True
    return [float("".join(groups[: g // 2])), float("".join(groups[g // 2:]))], True


def numbers_in(line: str) -> tuple[list[float], bool]:
    """Valeurs chiffrées d'une ligne (ordre de lecture) ; le booléen indique une coupure incertaine (texte sans « ¦ »)."""
    if SEP in line:
        cells = [c.strip() for c in line.split(SEP)]
        n_num = sum(_parse_cell(c) is not None for c in cells)
        n_dash = sum(c in ("-", "–", "—") for c in cells)
        vals = []
        for k, c in enumerate(cells):
            v = _parse_cell(c)
            if v is None:
                continue
            # « - ¦ 1 298 674 972 ¦ 1 400 692 889 » : le signe moins, seul dans sa cellule, est celui du nombre qui suit ;
            # « - ¦ 2 750 000 » (une seule colonne chiffrée) : tiret = colonne vide
            if v > 0 and k > 0 and cells[k - 1] in ("-", "–", "—") and (n_num >= 2 or n_dash >= 2):
                v = -v
            vals.append(v)
        return vals, False
    vals, ambiguous = [], False
    for m in re.finditer(r"\(?-?\d{1,3}(?:[ \u00a0\u202f.]\d{3})+\)?|\(?-?\d+\)?", line):
        tok = m.group(0)
        neg = tok.startswith("(") or "-" in tok
        groups = re.findall(r"\d+", tok)
        parts, amb = _split_run(groups) if len(groups) > 1 else ([float(groups[0])], False)
        ambiguous |= amb
        vals += [-v if neg else v for v in parts]
    return vals, ambiguous


def _delta_pair(vals: list[float], seg: str) -> tuple[float, float] | None:
    """Colonnes « a, b, écart, % » (éventuellement suivies d'autres colonnes de variation) : (N, N-1). Le pourcentage est rapporté à
    l'année la plus ancienne. Si le signe « - » est seul dans sa cellule, il est perdu : écart = |a| + |b| signifie que l'une des deux
    valeurs est négative (la plus récente si le pourcentage est négatif). Sans pourcentage, l'ordre est inconnu : None."""
    if len(vals) < 3:
        return None
    a, b, d = vals[:3]
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*%", seg)
    if not m or not a or not b:
        return None
    tol = max(0.51, 0.001 * abs(a))
    plain = abs(abs(d) - abs(a - b)) <= tol
    mixed = abs(abs(d) - (abs(a) + abs(b))) <= tol
    if not (plain or mixed):
        return None
    pct = float(m.group(1).replace(",", "."))
    first_old = abs(abs(pct) - abs(d) / abs(a) * 100) < abs(abs(pct) - abs(d) / abs(b) * 100)
    if plain:
        return (b, a) if first_old else (a, b)
    old, new = (a, b) if first_old else (b, a)
    old, new = abs(old), abs(new)
    if pct < 0:
        new = -new
    else:
        old = -old
    return new, old


def _pick_pair(vals: list[float], seg: str, reverse: bool) -> list[float]:
    """Valeurs (N, N-1) d'un poste : colonnes « N, N-1, écart, % » (le % dit laquelle est l'ancienne), sinon les deux dernières valeurs
    (« brut, amortissements, net N, net N-1 »), inversées si l'en-tête annonce N-1 avant N."""
    fixed = _delta_pair(vals, seg)
    if fixed:
        return list(fixed)
    if len(vals) == 4 and abs(vals[0] - vals[1] - vals[2]) <= max(1.5, 0.0005 * abs(vals[0])):
        return [vals[2], vals[3]]                # brut, amortissements, net N, net N-1 : l'ordre est connu, quel que soit l'en-tête
    if len(vals) == 3 and abs(vals[0] - vals[1] - vals[2]) <= max(1.5, 0.0005 * abs(vals[0])):
        return [vals[0], vals[1]]                # N, N-1, variation (écart = N - N-1) : la dernière colonne n'est pas un exercice
    pair = vals[-2:] if len(vals) >= 2 else vals
    return pair[::-1] if reverse and len(pair) == 2 else pair


def _significant(vals: list[float]) -> list[float]:
    big = [v for v in vals if abs(v) >= 100]      # écarte les numéros de note / références (1, 12...)
    return big if big else vals


# --------------------------------------------------------------------------------------------- analyse
def _label(line: str) -> str:
    cells = [c for c in line.split(SEP)] if SEP in line else [line]
    text = " ".join(c for c in cells if sum(ch.isalpha() for ch in c) >= 2) if SEP in line else re.sub(r"[\d\s.,()\-]+$", "", line)
    return _norm(text)


def _find_year(title: str, text: str) -> int | None:
    t = _norm(title)
    if (m := _YEAR_TITLE.search(t)):
        return int(m.group(1))
    head = _norm(text[:20000])
    years = Counter(int(y) for y in _YEAR_DEC.findall(head))
    return years.most_common(1)[0][0] if years else None


_UNITS = ((1e3, r"en milliers? de (?:f ?\.? ?cfa|francs?)|\(?milliers de (?:f ?\.? ?cfa|francs?)|en milliers"),
          (1e6, r"en millions? de (?:f ?\.? ?cfa|francs?)|millions de f"),
          (1e9, r"en milliards? de (?:f ?\.? ?cfa|francs?)|\(en milliards\)"))


def _detect_unit(text: str) -> float | None:
    """Unité annoncée : la plus citée (un tableau de chiffres clés « en milliards » ne doit pas l'emporter sur des états « en millions »)."""
    n = _norm(text[:30000])
    found = [(len(re.findall(rx, n)), -(m.start() if (m := re.search(rx, n)) else 0), u) for u, rx in _UNITS]
    found = [f for f in found if f[0]]
    return max(found)[2] if found else None


_OCR_BETWEEN_NUMBERS = re.compile(r"(?<=\d)\s*[|\]\[!]\s*(?=\d)")
_OCR_NOISE = re.compile(r"[|\[\]{}!]")
_OCR_NUM_SLASH_LABEL = re.compile(r"(?<=\d)\s*/\s*(?=[A-Za-zÀ-ÿ])")          # « 5 226 091 890/Primes & réserves »
_OCR_STRAY_O = re.compile(rf"{SEP}\s*[O0]\s+(?=[A-ZÀ-Ý][a-zà-ÿ])")             # « 0 ¦ O Capital social » : reste d'une barre lue « O »


def clean_ocr_text(text: str) -> str:
    """Nettoie les artefacts d'OCR collés aux nombres (« 622] », « |Primes », « 3 150 000 000! ») : une barre entre deux nombres
    devient un séparateur de colonne, les autres signes parasites disparaissent."""
    if text.count(SEP) < 10 or not _OCR_NOISE.search(text):      # texte sans tableau reconnu (pas de « ¦ ») : on ne touche à rien
        return text
    text = _OCR_NUM_SLASH_LABEL.sub(f" {SEP} ", text)
    text = _OCR_NOISE.sub(" ", _OCR_BETWEEN_NUMBERS.sub(f" {SEP} ", text))
    return _OCR_STRAY_O.sub(f" {SEP} ", text)


# Entités distinctes du titre cotées dans le même dépôt (filiales ou sociétés fusionnées plus tard) : « … Exercice 2011 (SARI CI) ».
# Leurs états ne sont pas ceux de la société cotée. (Les noms d'anciennes dénominations — Shell CI, SAGA CI, PH CI, SAFCA… — sont gardés.)
_OTHER_ENTITY = re.compile(r"\((?:sari(?: ci)?|ceda|nei|sda(?: ci)?|sivom(?: ci)?|sivoa)\)\s*$")


def parse_statement(title: str, text: str) -> tuple[dict | None, str]:
    """-> (résultat, raison). Résultat None si l'état n'est pas un exercice annuel exploitable (la raison dit pourquoi).
    Résultat : {year, framework, scope, current{champ: M FCFA}, previous{...}, warnings[], evidence{champ: ligne}}."""
    text = clean_ocr_text(text)
    nt = _norm(title)
    if _OTHER_ENTITY.search(nt):
        return None, "états d'une filiale ou d'une entité distincte (titre entre parenthèses)"
    if _INTERIM.search(nt) and not _YEAR_TITLE.search(nt):
        return None, "période intermédiaire"
    year = _find_year(title, text)
    if year is None:
        return None, "exercice introuvable"
    head_n = _norm(text[:30000])
    n_usd = len(re.findall(r"\busd\b|\bus ?\$|\bdollars?\b", head_n))
    if n_usd >= 3 and n_usd > len(re.findall(r"f ?\.? ?cfa|\bxof\b|francs? cfa", head_n)):
        return None, "devise autre que le FCFA"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    nlines = [_norm(ln) for ln in lines]
    # ordre des colonnes : un en-tête « 2025 ¦ 2024 » (N puis N-1) ou l'inverse
    reverse = False
    for ln in nlines[:400]:
        ys = re.findall(r"(?<!\d)(20\d{2})(?!\d)", re.sub(r"(?<!\d)2 (0\d{2})(?!\d)", r"2\1", ln))
        if len(ys) >= 2 and ys[0] != ys[1] and abs(int(ys[0]) - int(ys[1])) == 1 and (SEP in ln or len(ln) < 60):
            reverse = int(ys[0]) < int(ys[1])
            break
    cands: dict[str, list[tuple[int, int, list[float], bool, str]]] = {f: [] for f in FIELDS}
    passif: list[float] = []
    passif_prio, passif_seg = 0, ""
    extra: dict[str, list[tuple[list[float], str]]] = {}
    parts: dict[str, list[tuple[list[float], str]]] = {}
    two: dict[str, tuple[list[float], str]] = {}
    for i, nl in enumerate(nlines):
        entries = _segments(lines[i]) if SEP in lines[i] else [(nl, lines[i])]
        for lab, seg in entries:
            lab = re.sub(r"^[^a-z0-9]+", "", lab)         # « [TOTAL CAPITAUX PROPRES » : crochet / barre de tableau en tête
            for field, rules in RULES.items():
                for prio, rx in rules:
                    if not rx.search(lab):
                        continue
                    vals, amb = numbers_in(seg)
                    if not vals:   # mise en page éclatée : les chiffres sont sur la ligne suivante
                        for j in (i + 1, i + 2):
                            if j < len(lines) and not re.search(r"[a-zA-Z]{3,}", lines[j]):
                                vals, amb = numbers_in(lines[j])
                                if vals:
                                    break
                    vals = _significant(vals)
                    if vals:
                        cands[field].append((prio, -i, vals, amb, seg))
                    break
            for key, rx in _BANK_EQUITY_PARTS.items():
                if rx.search(lab):
                    pv, _ = numbers_in(seg)
                    if pv:
                        parts.setdefault(key, []).append((pv, seg))
            alts = [lab]
            lab_cells = []
            for c in seg.split(SEP):          # « Charges immobilisées ¦ Capital ¦ 4 500 000 » : cellule d'actif vide, le libellé de passif est le dernier
                if _parse_cell(c) is not None:
                    break
                if sum(ch.isalpha() for ch in c) >= 2:
                    lab_cells.append(c)
            if len(lab_cells) > 1:
                alts.append(re.sub(r"^[^a-z0-9]+", "", _norm(lab_cells[-1])))
            for key, rx in {**_TWO_COL_EQUITY, **_TWO_COL_OTHER}.items():
                if any(rx.search(a_) for a_ in alts):
                    tv, _ = numbers_in(seg)
                    if tv and key not in two:          # première occurrence = celle du bilan
                        two[key] = (tv, seg)
            for key, rx in _FALLBACK_LABELS.items():
                if rx.search(lab):
                    fv, _ = numbers_in(seg)
                    if key == "tp" and len(fv) == 2 and sum(abs(v) < 100 for v in fv) == 1:
                        # « Trésorerie - passif ¦ 2 ¦ 2 728 185 069 » : une colonne tronquée (≈ 0) ; on garde sa position
                        fv = [0.0 if abs(v) < 100 else v for v in fv]
                        extra.setdefault(key, []).append((fv, seg))
                    else:
                        extra.setdefault(key, []).append((_significant(fv), seg))
            if _TOTAL_PASSIF.search(lab) or _PASSIF_ET_CP.search(lab):
                v, _ = numbers_in(seg)
                pr = 2 if _PASSIF_ET_CP.search(lab) else 1        # « total passif » seul peut exclure les capitaux propres
                if v and pr > passif_prio:
                    passif, passif_prio, passif_seg = _significant(v), pr, seg
    cur, prev, evidence, warnings = {}, {}, {}, []
    for field, lst in cands.items():
        if not lst:
            continue
        prio, _, vals, amb, line = max(lst, key=lambda c: (c[0], c[1]))
        pair = _pick_pair(vals, line, reverse)
        if len(pair) == 2:
            cur[field], prev[field] = pair[-2], pair[-1]
        else:
            cur[field] = pair[0]
        evidence[field] = line[:160]
        if amb:
            warnings.append(f"{field}: colonnes collées, coupure estimée")
    # bilan dont seule la page « passif » est lisible : le « TOTAL GENERAL » du passif vaut le total actif
    if "total_assets" not in cur and "equity" in cur:
        gt = max(((v, sg) for v, sg in extra.get("gt", []) if v), key=lambda c: abs(c[0][0]), default=None)
        if gt:
            cur["total_assets"], prev_ta = (lambda p: (p[-2], p[-1]) if len(p) == 2 else (p[0], None))(_pick_pair(gt[0], gt[1], reverse))
            if prev_ta is not None:
                prev["total_assets"] = prev_ta
            evidence["total_assets"] = gt[1][:160]
            warnings.append("total actif : repris du total général du passif")
    # bilan dont les totaux n'ont pas de libellé (« TOTAL ¦ x ¦ y » deux fois) : le seul total répété à l'identique
    # et plus grand que tous les autres est le total actif (= total passif)
    if "total_assets" not in cur:
        bts = [(v, sg) for v, sg in extra.get("bt", []) if len(v) >= 1]
        keyf = lambda v: tuple(round(x) for x in v)
        counts: dict[tuple, int] = {}
        for v, _sg in bts:
            counts[keyf(v)] = counts.get(keyf(v), 0) + 1
        rep = [(v, sg) for v, sg in bts if counts[keyf(v)] >= 2]
        if rep:
            top = max(rep, key=lambda c: abs(c[0][0]))
            if abs(top[0][0]) >= max(abs(v[0]) for v, _ in bts):
                bp = _pick_pair(top[0], top[1], reverse)
                cur["total_assets"] = bp[-2] if len(bp) == 2 else bp[0]
                if len(bp) == 2:
                    prev["total_assets"] = bp[-1]
                evidence["total_assets"] = top[1][:160]
                warnings.append("total actif : repris du « TOTAL » répété (actif = passif)")
    # banque dont la ligne « total actif » est illisible (scan) : le total du passif vaut le total actif
    if "total_assets" not in cur and "equity" in cur and passif and _BANK_MARKER.search(head_n):
        pp_ = _pick_pair(passif, passif_seg, reverse)
        cur["total_assets"] = pp_[-2] if len(pp_) == 2 else pp_[0]
        if len(pp_) == 2:
            prev["total_assets"] = pp_[-1]
        evidence["total_assets"] = passif_seg[:160]
        warnings.append("total actif : repris du total du passif")
    # petites entités sans ligne « capitaux propres » : actif − passif circulant − dettes financières − trésorerie passif
    if "equity" not in cur and "total_assets" in cur:
        def _col(key):
            for v, sg in extra.get(key, []):
                if v:
                    return _pick_pair(v, sg, reverse)
            return None
        pc, dfin = _col("pc"), _col("df")
        has_tp = bool(extra.get("tp"))
        tp = _col("tp") or [0.0, 0.0]
        if pc and dfin and has_tp:
            def _tpv(idx):
                if len(tp) == len(pc):
                    return tp[idx]
                return None      # une seule valeur : colonne inconnue, on ne devine pas

            def _eq(idx, ta_v):
                try:
                    t = _tpv(idx)
                    return None if t is None else ta_v - pc[idx] - dfin[idx] - t
                except IndexError:
                    return None
            eq0 = _eq(-2 if len(pc) == 2 and len(dfin) == 2 else 0, cur["total_assets"])
            if eq0 is not None and 0 < eq0 < abs(cur["total_assets"]):
                cur["equity"] = eq0
                if "total_assets" in prev and len(pc) == 2 and len(dfin) == 2:
                    eq1 = _eq(-1, prev["total_assets"])
                    if eq1 is not None and 0 < eq1 < abs(prev["total_assets"]):
                        prev["equity"] = eq1
                evidence["equity"] = "reconstitué : total actif − passif circulant − dettes financières"
                warnings.append("capitaux propres reconstitués (aucune ligne dédiée)")
    # banques : pas de ligne « total capitaux propres » ; somme capital + primes + réserves + écarts + report + résultat
    if "equity" not in cur and "total_assets" in cur and {"cap", "res", "rn"} <= parts.keys() and (
            _BANK_MARKER.search(head_n)):
        pairs = {k: _pick_pair(v[0][0], v[0][1], reverse) for k, v in parts.items()}
        ta_pair = [cur["total_assets"]] + ([prev["total_assets"]] if "total_assets" in prev else [])

        def _bank_eq(idx):
            try:
                return sum(p[idx] for p in pairs.values())
            except IndexError:
                return None
        n_cols = min(len(p) for p in pairs.values())
        e0 = _bank_eq(0) if n_cols == 1 else _bank_eq(-2)
        if e0 is not None and 0.01 <= e0 / abs(ta_pair[0]) <= 0.3:
            cur["equity"] = e0
            if len(ta_pair) == 2 and n_cols == 2:
                e1 = _bank_eq(-1)
                if e1 is not None and 0.01 <= e1 / abs(ta_pair[1]) <= 0.3:
                    prev["equity"] = e1
            evidence["equity"] = "reconstitué : capital + primes + réserves + écarts + report + résultat"
            warnings.append("capitaux propres de banque reconstitués (somme des postes)")
    # bilan sur deux colonnes sans « total capitaux propres » : capital + primes et réserves + résultat (+ autres, + subventions),
    # accepté seulement si capitaux propres + autres postes du passif = total actif (à 1 % près)
    _eq_order = ("cap", "pr", "prm", "res", "rl", "rlib", "eca", "rep", "rn", "aut", "sub")
    if ("equity" not in cur and "total_assets" in cur and "cap" in two and "rn" in two
            and sum(k in two for k in _eq_order if k not in ("cap", "rn")) >= 1):
        # Les postes de capitaux propres n'ont pas tous la même présentation (un total « Réserves » + ses détails, un « Report à nouveau »
        # repris plus loin dans un tableau d'affectation, « Emprunts » détaillant « Dettes financières »…). On cherche donc, parmi les
        # combinaisons de postes lus, la plus complète pour laquelle le passif boucle sur le total actif (à 1 %).
        from itertools import combinations
        ot_sets = [[k for k in ("df", "prov", "pc", "tp") if k in two],
                   [k for k in ("df", "adf", "emp", "prov", "pc", "tp") if k in two],
                   [k for k in ("adf", "emp", "prov", "pc", "tp") if k in two]]
        ta_cols = {0: cur["total_assets"]}
        if "total_assets" in prev:
            ta_cols[1] = prev["total_assets"]
        pairs_all = {k: _pick_pair(*two[k], reverse) for k in set(_eq_order) | {"df", "adf", "emp", "prov", "pc", "tp"} if k in two}
        optional = [k for k in _eq_order if k in two and k not in ("cap", "rn") and len(pairs_all[k]) == 2]
        found = None
        if len(pairs_all.get("cap", [])) == 2 and len(pairs_all.get("rn", [])) == 2:
            for size in range(len(optional), 0, -1):
                for extra_keys in combinations(optional, size):
                    eq_keys = [k for k in _eq_order if k in ("cap", "rn") or k in extra_keys]
                    for ot_keys in ot_sets:
                        ot_keys = [k for k in ot_keys if len(pairs_all[k]) == 2]
                        if len(ot_keys) < 2:
                            continue
                        got = {}
                        for col, ta_v in ta_cols.items():
                            eq_v = sum(pairs_all[k][col] for k in eq_keys)
                            oth = sum(pairs_all[k][col] for k in ot_keys)
                            if ta_v and abs(ta_v - eq_v - oth) <= 0.01 * abs(ta_v) and 0 < eq_v < abs(ta_v):
                                got[col] = eq_v
                        if 0 in got:
                            found = (eq_keys, got)
                            break
                    if found:
                        break
                if found:
                    break
        if found:
            eq_keys, got = found
            cur["equity"] = got[0]
            if 1 in got:
                prev["equity"] = got[1]
            evidence["equity"] = "reconstitué : " + " + ".join(eq_keys) + " (passif bouclé sur le total actif)"
            warnings.append("capitaux propres reconstitués (somme des postes, passif bouclé)")
            # Le résultat net du bilan porte son signe ; celui du compte de résultat peut l'avoir perdu (OCR : « - » non lu).
            for col_i, dest in ((0, cur), (1, prev)):
                rn_b = pairs_all["rn"][col_i] if len(pairs_all.get("rn", [])) == 2 else None
                rn_d = dest.get("net_income")
                if rn_b and rn_d and rn_b * rn_d < 0 and abs(abs(rn_b) - abs(rn_d)) <= 0.005 * abs(rn_b):
                    dest["net_income"] = rn_b
                    warnings.append("résultat net : signe repris du bilan")
    if "total_assets" not in cur or "equity" not in cur:
        return None, "total actif ou capitaux propres introuvable"

    # unité : mention explicite, sinon la seule échelle qui donne un total actif plausible
    explicit = _detect_unit(text)
    ta = abs(cur["total_assets"])
    factor = None
    for f in ([explicit] if explicit else []) + [1.0, 1e3, 1e6]:
        if TOTAL_ASSETS_RANGE_M[0] <= ta * f / 1e6 <= TOTAL_ASSETS_RANGE_M[1]:
            factor = f
            break
    if factor is None:
        return None, "unité incohérente (total actif hors plage)"
    if explicit and factor != explicit:
        warnings.append("unité annoncée incohérente, échelle déduite du total actif")

    def scale(d: dict) -> dict:
        return {k: v * factor / 1e6 for k, v in d.items()}
    cur, prev = scale(cur), scale(prev)
    # garde-fous : valeurs impossibles écartées plutôt que stockées
    for d in (cur, prev):
        ta_d = d.get("total_assets")
        if ta_d and ta_d > 0:
            if d.get("equity") is not None and d["equity"] > ta_d * 1.02:
                warnings.append("capitaux propres > total actif : écarté")
                d.pop("equity")
            for k in ("financial_debt", "cash_assets", "cash_liabilities"):
                if d.get(k) is not None and abs(d[k]) > ta_d * 1.02:
                    warnings.append(f"{k} > total actif : écarté")
                    d.pop(k)
                elif d.get(k) is not None and 0 < abs(d[k]) < 2e-4 * ta_d:
                    warnings.append(f"{k} : valeur infime (lecture douteuse), écartée")
                    d.pop(k)
            if d.get("net_income") is not None and abs(d["net_income"]) > ta_d:
                # bilan en millions mais compte de résultat en francs (ou en milliers) : on tente l'échelle de la ligne
                for f in (1e3, 1e6):
                    if abs(d["net_income"]) / f <= 0.6 * ta_d:
                        d["net_income"] /= f
                        warnings.append("résultat net : unité de la ligne rectifiée")
                        break
                else:
                    warnings.append("résultat net > total actif : écarté")
                    d.pop("net_income")
    pp = _pick_pair(passif, passif_seg, reverse) if passif else []
    ta_cols = [cur["total_assets"]] + ([prev["total_assets"]] if "total_assets" in prev else [])
    if pp and not all(abs(pv * factor / 1e6 - ta) <= 0.02 * abs(ta) for pv, ta in zip(pp[:2], ta_cols)):
        warnings.append("total passif ≠ total actif : lecture à vérifier")
    head = _norm(title + " " + text[:6000])
    framework = ("ifrs" if "ifrs" in head else
                 "bancaire" if ("produit net bancaire" in head or "operations avec la clientele" in head) else "syscohada")
    scope = "consolide" if "consolid" in head else "social"
    if "equity" not in cur:
        return None, "capitaux propres incohérents"
    return {"year": year, "framework": framework, "scope": scope, "current": cur, "previous": prev,
            "warnings": warnings, "evidence": evidence}, "ok"


# ----------------------------------------------------------------------------------- société d'après le titre
TITLE_OVERRIDES = {"vivo energy": "SHEC", "totalenergies marketing ci": "TTLC", "totalenergies marketing cote d'ivoire": "TTLC",
                   "totalenergies marketing senegal": "TTLS", "cie ci": "CIEC", "sodeci": "SDCC", "orange ci": "ORAC",
                   # noms tels qu'ils apparaissent dans les titres de la BRVM (écrits normalisés : sans accents ni ponctuation)
                   "cie": "CIEC", "sode ci": "SDCC", "sgb cote d'ivoire": "SGBC", "societe generale ci": "SGBC",
                   "sib cote d'ivoire": "SIBC", "smb": "SMBC", "total sn": "TTLS", "air liquide": "SIVC", "air liquide ci": "SIVC",
                   "filtissac ci": "FTSC", "filtisac ci": "FTSC", "boa cote d'voire": "BOAC",
                   "bank of africa bf": "BOABF", "boa bf": "BOABF", "bank of africa bn": "BOAB", "bank of africa ng": "BOAN",
                   "bank of africa ml": "BOAM", "bank of africa sn": "BOAS",
                   "banque internationale pour l'industrie et le commerce du benin": "BICB",
                   "bollore trans log ci": "SDSC", "bollore trans log": "SDSC",
                   "ecobank trans incorp": "ETIT", "ecobank trans incorp tg": "ETIT", "ecobank tg": "ETIT", "eti": "ETIT", "eti togo": "ETIT"}
_NOT_A_COMPANY = re.compile(r"\b(?:etats?|exercices?|semestre|annuel|certifies|approuves|provisoires?|attestation|rapport)\b|\b20\d{2}\b")


def code_from_title(title: str) -> str | None:
    """« SUCRIVOIRE CI : Etats financiers - Exercice 2025 » -> « SCRC ». None si la société n'est pas reconnue.
    Formes gérées : « SOCIÉTÉ : Etats financiers … », « Etats financiers approuvés - SOCIÉTÉ - Exercice 2015 », « … - SOCIÉTÉ »."""
    from app.nlp import companies

    pieces = [p.strip() for p in re.split(r"\s[:\-–]\s", title) if p.strip()]
    first = pieces[0] if " : " in title and pieces else None
    cands = ([first] if first else []) + [p for p in reversed(pieces) if p != first]
    for company in cands:
        company = re.sub(r"\(.*?\)", " ", company)      # « (SIVOM) », « (SHELL CI) »
        n = _norm(company)
        key = companies.normalize(company)
        if _NOT_A_COMPANY.search(n) and key not in TITLE_OVERRIDES:
            continue
        if n in TITLE_OVERRIDES or key in TITLE_OVERRIDES:
            return TITLE_OVERRIDES.get(n) or TITLE_OVERRIDES[key]
        code = companies.company_to_code(company)
        if code:
            return code
    return companies.dominant(companies.find_mentions(title), set(companies.find_mentions(title)))
