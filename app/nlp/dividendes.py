"""Extraction des dividendes dans les documents officiels de la BRVM (calendriers et avis de paiement, convocations d'AG,
projets de résolution, communiqués d'émetteurs) : montant par action, exercice, dates de détachement et de paiement.

Les montants des AG sont des PROPOSITIONS (l'assemblée peut les modifier) ; les calendriers et avis de la BRVM donnent le montant
effectivement payé et les vraies dates. L'ordre de fiabilité est dans FIABILITE ; en cas de conflit on garde la source la plus fiable.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date

NOMBRE = r"\d{1,3}(?:[ . ]\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
MONNAIE = r"(?:F\s?\.?\s?CFA|FCFA|francs?\s+CFA|F\s?CFA)"
MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "août": 8, "aout": 8,
        "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
MAX_PAR_ACTION = 100_000  # FCFA ; au-delà ce n'est pas un dividende par action
FIABILITE = {"calendrier": 4, "esv": 4, "richbourse": 3, "avis": 3, "communique": 2, "ag": 1}

# Noms du calendrier BRVM (+ code pays BRVM : BN = Bénin) -> ticker. Les noms inconnus sont listés par le script, jamais devinés.
ALIAS = {
    "BOA BF": "BOABF.BF", "BOA CI": "BOAC.CI", "BOA BN": "BOAB.BJ", "BOA ML": "BOAM.ML", "BOA NE": "BOAN.NE", "BOA SN": "BOAS.SN",
    "SONATEL SN": "SNTS.SN", "BICI CI": "BICC.CI", "SITAB CI": "STBC.CI", "TOTALENERGIES MARKETING CI": "TTLC.CI", "TOTAL CI": "TTLC.CI",
    "TOTALENERGIES MARKETING SN": "TTLS.SN", "TOTAL SN": "TTLS.SN", "PALM CI": "PALC.CI", "SMB CI": "SMBC.CI", "SODE CI": "SDCC.CI",
    "BIIC BN": "BICB.BJ", "SGB CI": "SGBC.CI", "SIB CI": "SIBC.CI", "SOLIBRA CI": "SLBC.CI", "SAPH CI": "SPHC.CI", "SICOR CI": "SICC.CI",
    "SOGB CI": "SOGC.CI", "SUCRIVOIRE CI": "SCRC.CI", "UNILEVER CI": "UNLC.CI", "UNIWAX CI": "UNXC.CI", "NESTLE CI": "NTLC.CI",
    "NSIA BANQUE CI": "NSBC.CI", "ECOBANK CI": "ECOC.CI", "ETI TG": "ETIT.TG", "ORANGE CI": "ORAC.CI", "ORAGROUP TG": "ORGT.TG",
    "CFAO CI": "CFAC.CI", "FILTISAC CI": "FTSC.CI", "CIE CI": "CIEC.CI", "SERVAIR ABIDJAN CI": "ABJC.CI", "VIVO ENERGY CI": "SHEC.CI",
    "SETAO CI": "STAC.CI", "ERIUM CI": "SIVC.CI", "SICABLE CI": "CABC.CI", "BERNABE CI": "BNBC.CI", "AGL CI": "SDSC.CI",
    "CROWN SIEM CI": "SEMC.CI", "SAFCA CI": "SAFC.CI", "NEI CEDA CI": "NEIC.CI", "ONATEL BF": "ONTBF.BF", "CORIS BANK INTERNATIONAL BF": "CBIBF.BF",
    "SOCIETE IVOIRIENNE DE BANQUE CI": "SIBC.CI", "SOCIETE GENERALE CI": "SGBC.CI", "CFAO MOTORS CI": "CFAC.CI",
    "AFRICA GLOBAL LOGISTICS CI": "SDSC.CI", "TRACTAFRIC MOTORS CI": "PRSC.CI", "CORIS BANK INT. BF": "CBIBF.BF",
    "LNB BN": "LNBB.BJ", "BRIDGE BANK GROUP CI": "BBGC.CI", "SIEM CI": "SEMC.CI",
}


def nombre_fr(s: str) -> float | None:
    """« 4.500 » -> 4500 ; « 185,71 » -> 185.71 ; « 1 655 » -> 1655 ; « 0,9184 » -> 0.9184 (virgule = décimale, point/espace = milliers)."""
    s = (s or "").strip().replace(" ", " ")
    if not re.fullmatch(NOMBRE, s):
        return None
    if "," in s:
        ent, dec = s.rsplit(",", 1)
        return float(re.sub(r"[ .]", "", ent) + "." + dec)
    return float(re.sub(r"[ .]", "", s))


def _jour(j: str, mois: str, an: str) -> date | None:
    m = MOIS.get(mois.lower().replace("û", "û"))
    try:
        return date(int(re.sub(r"\s", "", an)), m, 1 if j.lower().startswith("1er") else int(j)) if m else None
    except ValueError:
        return None


# --- calendriers de paiement (BRVM) ---------------------------------------------------------------------------------
LIGNE_CAL = re.compile(
    r"(?P<nom>[A-ZÉÈ][A-Z0-9ÉÈ'’&.\- ]*?)\s+(?P<pays>CI|SN|BF|BN|BJ|ML|NE|TG|GW)\s+(?P<montant>\d[\d ]*?(?:[,.]\d+)?)\s*(?P<brut>\(\*\))?\s*"
    r"(?P<avis>\d{2,3}-\d{4})\s+BRVM\s?DG\s+(?P<pub>\d{2}/\d{2}/\d{4})\s+(?P<ex>\d{2}/\d{2}/\d{4})\s+(?P<pay>\d{2}/\d{2}/\d{4})")


def _d(s: str) -> date:
    j, m, a = s.split("/")
    return date(int(a), int(m), int(j))


def parse_calendrier(texte: str, exercice: int | None = None) -> list[dict]:
    """Lignes « SONATEL SN 1 655 082-2025 BRVMDG 18/04/2025 20/05/2025 22/05/2025 » : montant net par action, (*) = brut,
    date de publication, de détachement (ex-dividende) et de paiement. `exercice` : celui du calendrier (titre du document)."""
    t = re.sub(r"\s+", " ", texte or "")
    out = []
    for m in LIGNE_CAL.finditer(t):
        nom = re.sub(r"\s+", " ", m["nom"]).strip(" -")
        # le nom peut avoir englobé de l'en-tête en majuscules (« CALENDRIER DE PAIEMENT DES DIVIDENDES TOTALENERGIES… ») : on garde la fin
        nom = re.sub(r"^.*?(?:DIVIDENDES?|ANNEE\s*:\s*\d{4})\s+", "", nom)
        nom = re.sub(r"^T-\d\s+T\s+", "", nom)  # étiquettes de colonnes « T-2 T » collées au premier nom
        montant = nombre_fr(m["montant"].strip())
        if montant is None:
            continue
        out.append({"nom": nom, "pays": m["pays"], "cle": f"{nom} {m['pays']}".replace(f" {m['pays']} {m['pays']}", f" {m['pays']}"),
                    "montant": montant, "type_montant": "brut" if m["brut"] else "net", "avis": m["avis"], "publication": _d(m["pub"]),
                    "detachement": _d(m["ex"]), "paiement": _d(m["pay"]), "exercice": exercice})
    return out


def ticker_calendrier(cle: str) -> str | None:
    cle = re.sub(r"\s+", " ", cle.upper().replace("’", "'")).strip()
    return ALIAS.get(cle)


# --- convocations d'AG, résolutions, communiqués, avis ----------------------------------------------------------------
_BRUT = [
    rf"dividende\s+(?:ordinaire\s+)?brut(?:\s+unitaire)?(?:\s+servi\s+[^.]{{0,40}}?)?(?:\s+(?:de|à|:|fixé\s+à|ainsi\s+fixé\s+à|serait\s+ainsi\s+fixé\s+à))?\s*({NOMBRE})\s*{MONNAIE}",
    rf"fixe\s+à\s+({NOMBRE})\s*{MONNAIE}\s+le\s+dividende\s+brut",
    rf"({NOMBRE})\s*{MONNAIE}\s+brut\s+par\s+action",
    rf"Dividendes?\s*/\s*action\s*\(FCFA\)\s*-\s*brut\s+({NOMBRE})",
    rf"dividende[^.]{{0,60}}?s[’']élève\s+à\s+({NOMBRE})\s*{MONNAIE}",
    rf"soit\s+(?:un\s+montant\s+de\s+)?({NOMBRE})\s*{MONNAIE}\s*(?:brut\s+)?par\s+action",
    rf"dividende\s+total\s+de[^.]{{0,60}}?soit\s+({NOMBRE})\s*{MONNAIE}\s+par\s+action",
]
_NET = [
    rf"dividende\s+net(?:\s+d[’']impôt)?[^.]{{0,60}}?(?:de|à|:|rémunération\s+de)\s*({NOMBRE})\s*{MONNAIE}",
    rf"({NOMBRE})\s*{MONNAIE}\s+net\s+par\s+action",
    rf"Dividendes?\s*/\s*action\s*\(FCFA\)\s*-\s*net\s+({NOMBRE})",
    rf"dividende\s+net\s+par\s+action\s+de\s*(?:F\s?CFA\s*:)?\s*({NOMBRE})",
]
_EXERCICE = [r"exercice\s+(?:social\s+)?(?:clos\s+le\s+31\s+d[ée]cembre\s+)?(20\d\d)", r"(?:au\s+titre\s+de\s+l[’']exercice|exercice)\s+(20\d\d)"]
_PAIEMENT = re.compile(r"paiement[^.]{0,120}?(?:à\s+compter\s+du|à\s+partir\s+du|au\s+plus\s+tard\s+le|le)\s+(\d{1,2}|1er)\s+([A-Za-zéûÉ]+)\s+(20\s?\d\s?\d)", re.I)


def _premier(patterns: list[str], texte: str) -> float | None:
    for p in patterns:
        for m in re.finditer(p, texte, re.I):
            v = nombre_fr(m.group(1))
            if v is not None and v > 0:
                return v
    return None


def parse_resolution(texte: str, publie: date | None = None) -> dict | None:
    """Dividende par action annoncé dans un texte d'AG, de résolution, de communiqué ou d'avis : {brut, net, exercice, paiement}
    ou None si aucun montant par action n'est reconnu (ex. « pas de distribution », ordre du jour seul)."""
    t = re.sub(r"\s+", " ", texte or "")
    if re.search(r"pas\s+de\s+distribution\s+de\s+dividende", t, re.I) and not _premier(_BRUT, t):
        return {"brut": 0.0, "net": 0.0, "exercice": _exercice(t, publie), "paiement": None, "aucun": True}
    brut, net = _premier(_BRUT, t), _premier(_NET, t)
    brut, net = (None if v is not None and v > MAX_PAR_ACTION else v for v in (brut, net))  # un total en FCFA pris pour un montant par action
    if brut is not None and net is not None and not 0.75 <= net / brut <= 1.0:
        brut = net = None  # incohérents : on ne devine pas lequel est bon
    if brut is None and net is None:
        return None
    pay = _PAIEMENT.search(t)
    return {"brut": brut, "net": net, "exercice": _exercice(t, publie), "aucun": False,
            "paiement": _jour(pay[1], pay[2], pay[3]) if pay else None}


def _exercice(t: str, publie: date | None) -> int | None:
    ans = [int(m.group(1)) for p in _EXERCICE for m in re.finditer(p, t, re.I)]
    if publie:  # l'exercice d'un document est celui de l'année précédente (ou l'année en cours) : on écarte les autres années citées
        ans = [a for a in ans if publie.year - 2 <= a <= publie.year]
    if ans:
        return Counter(ans).most_common(1)[0][0]
    return publie.year - 1 if publie else None


def meilleur_par_exercice(lignes: list[dict]) -> dict[tuple[str, int], dict]:
    """{(ticker, exercice): ligne retenue} : source la plus fiable, puis montant le plus fréquent parmi les documents."""
    groupes: dict[tuple[str, int], list[dict]] = {}
    for l in lignes:
        if l.get("ticker") and l.get("exercice") and (l.get("brut") is not None or l.get("net") is not None):
            groupes.setdefault((l["ticker"], l["exercice"]), []).append(l)
    out = {}
    for k, g in groupes.items():
        top = max(FIABILITE[x["source"]] for x in g)
        g = [x for x in g if FIABILITE[x["source"]] == top]
        montant = Counter((x.get("brut"), x.get("net")) for x in g).most_common(1)[0][0]
        out[k] = next(x for x in g if (x.get("brut"), x.get("net")) == montant) | {"nb_documents": len(g)}
    return out


# --- échelle : cours et dividendes Sika sont ajustés des fractionnements, pas les montants lus dans les documents ------------
FACTEURS = (1, 2, 4, 5, 10, 20, 50, 100)


def _facteur_proche(rapport: float | None) -> int | None:
    """Facteur simple (1, 2, 5, 10…) le plus proche de `rapport` (montant du document / montant Sika), à 10 % près ; None sinon."""
    if not rapport or rapport <= 0:
        return None
    f = min(FACTEURS, key=lambda c: abs(rapport / c - 1))
    return f if abs(rapport / f - 1) <= 0.10 else None


def facteurs_echelle(rapports: dict[int, float | None], annees: list[int]) -> dict[int, tuple[int | None, str]]:
    """Pour un titre, {exercice: (facteur d'échelle, statut)}. `rapports` : montant du document / montant Sika, par exercice commun.
    Un exercice absent de Sika hérite du facteur de ses voisins connus s'ils concordent ; avant le plus ancien exercice connu on reprend
    celui-ci (un fractionnement ne peut que réduire le facteur avec le temps) ; après le plus récent, on ne devine pas."""
    connus = {y: f for y, r in rapports.items() if (f := _facteur_proche(r)) is not None}
    out: dict[int, tuple[int | None, str]] = {}
    for y in annees:
        if y in connus:
            out[y] = (connus[y], "sika")
        elif y in rapports:
            out[y] = (None, "desaccord")  # présent chez Sika mais le rapport n'est pas un facteur simple
        else:
            avant = [connus[a] for a in connus if a < y]
            apres = [connus[a] for a in connus if a > y]
            prev, nxt = (avant and connus[max(a for a in connus if a < y)]), (apres and connus[min(a for a in connus if a > y)])
            if prev and nxt:
                out[y] = (prev, "voisins") if prev == nxt else (None, "incertain")
            elif nxt:
                out[y] = (nxt, "extrapole")
            elif prev:
                out[y] = (prev, "incertain") if prev != 1 else (1, "extrapole")
            else:
                out[y] = (None, "non_verifiable")
    return out


def retenir(ligne: dict) -> tuple[bool, str]:
    """Une ligne extraite peut-elle entrer dans `dividendes_verses` ? (oui/non, raison). `ligne` : une ligne du CSV d'extraction après ajustement
    d'échelle (net_ajuste, statut_echelle, ecart_apres, rendement_net_pct)."""
    net = ligne.get("net_ajuste")
    if net is None or net != net or net <= 0:
        return False, "montant ou échelle non établis"
    if ligne.get("statut_echelle") not in ("sika", "voisins", "extrapole"):
        return False, f"échelle {ligne.get('statut_echelle')}"
    ecart = ligne.get("ecart_apres")
    if ecart is not None and ecart == ecart and ecart > 0.03:
        return False, "désaccord avec Sika"
    rend = ligne.get("rendement_net_pct")
    if rend is None or rend != rend:
        return False, "rendement non vérifiable (cours absent)"
    if not 0.3 <= rend <= 20:
        return False, f"rendement douteux ({rend} %)"
    return True, "ok"


def date_paiement_plausible(pay: date | None, exercice: int) -> date | None:
    """Garde la date de paiement seulement si elle tombe entre le 1er janvier de l'année suivant l'exercice et fin février de la suivante."""
    if pay and date(exercice + 1, 1, 1) <= pay <= date(exercice + 2, 2, 28):
        return pay
    return None
