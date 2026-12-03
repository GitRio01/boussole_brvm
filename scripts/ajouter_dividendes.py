r"""Ajoute (ou met à jour) les dividendes 2022-2025 du tableau Sika « Dividendes » transmis par captures d'écran (02/12/2026).

    python -m scripts.ajouter_dividendes            # SIMULATION : nouvelles lignes, montants révisés, lignes identiques, sociétés non reconnues
    python -m scripts.ajouter_dividendes --apply    # écrit en base

Même clé que la collecte Sika (sha256 « société|année ») : relancer ne crée aucun doublon. Montants en FCFA par action telle qu'affichée
par Sika ; « – » = pas de valeur (jamais remplacée par 0 ni estimée). Le ticker est rattaché quand la société est reconnue.
"""
import argparse
import hashlib

from sqlalchemy import select

from app.database import SessionLocal, check_connection
from app.models import Dividend, Instrument
from app.nlp import companies

ANNEES = (2022, 2023, 2024, 2025)
N = None
# société (nom tronqué par Sika) : (Div., Rend. %) pour 2022, 2023, 2024, 2025 ; None = « – »
DONNEES = {
    "AFRICA GLOBAL LOGIST": ((83, 3.22), (92, 6.59), (92, 6.81), (81, 6.04)),
    "BANK OF AFRICA BENIN": ((273, 10.30), (353, 11.87), (468, 14.72), (585, 15.88)),
    "BANK OF AFRICA BURKI": ((224, 7.23), (352, 13.54), (428, 12.26), (397, 13.08)),
    "BANK OF AFRICA CI": ((270, 4.61), (342, 9.24), (459, 13.31), (595, 11.90)),
    "BANK OF AFRICA MALI": (N, (96, 10.29), (237, 24.12), (305, 16.14)),
    "BANK OF AFRICA NIGER": ((355, 11.12), (381, 10.53), (209, 6.21), N),
    "BANK OF AFRICA SENEG": ((125, 7.98), (200, 12.24), (350, 16.41), (450, 14.29)),
    "BANQUE INTERNATIONAL": (N, N, (255, N), (255, N)),
    "BERNABE": ((150, 6.90), N, N, N),
    "BICICI": ((402, 5.43), (541, 7.90), (831, 11.09), (1157, 8.27)),
    "BRIDGE BANK GROUP CO": ((157, N), (169, N), (220, N), (312, N)),
    "CFAO CI": ((29, 2.41), (16, 1.71), (7, 0.84), (55, 9.24)),
    "CIE CI": ((158, 8.31), (171, 8.59), (158, 9.32), (206, 9.38)),
    "CORIS BANK INTERNATI": ((525, 5.00), (790, 9.42), (555, 5.97), (900, 9.10)),
    "ECOBANK CI": ((549, 11.47), (594, 12.01), (708, 10.41), (781, 8.88)),
    "ETI TG": ((1, 3.36), N, N, (1, 5.74)),
    "FILTISAC CI": (N, (130, 8.13), (1727, 93.83), N),
    "LOTERIE NATIONALE DU": ((107, N), N, (276, N), (164, 3.47)),
    "NEI CEDA CI": ((35, 5.64), (82, 10.22), N, (140, 18.72)),
    "NESTLE CI": ((728, 15.81), (675, 8.19), (722, 9.78), (370, 4.64)),
    "NSIA BANQUE": ((364, 5.88), (455, 7.62), (671, 11.18), (676, 9.53)),
    "ONATEL BF": ((288, 7.30), (266, 8.33), (195, 8.55), (145, 6.33)),
    "ORANGE CI": ((753, 7.37), (780, 7.64), (660, 6.06), (704, 4.02)),
    "PALMCI": ((1214, 17.36), (563, 5.42), (451, 6.68), (441, 8.83)),
    "SAPH CI": ((294, 5.67), (65, 1.30), (324, 13.79), (430, 10.39)),
    "SERVAIR ABIDJAN CI": ((83, 4.73), (206, 15.91), N, (202, 10.61)),
    "SGBCI": ((1107, 10.45), (1547, 13.33), (1639, 10.21), (2293, 10.92)),
    "SICABLE CI": ((69, 6.80), (80, 6.80), (113, 10.16), (152, 14.62)),
    "SITAB": ((540, 8.74), (675, 9.85), (2090, 35.16), (1707, 23.39)),
    "SMB CI": ((720, 10.43), (1080, 15.88), (616, 5.85), (704, 8.18)),
    "SOCIETE IVOIRIENNE D": ((248, 6.21), (248, 5.40), (330, 12.34), (374, 10.52)),
    "SODECI": ((450, 10.48), (482, 8.82), (352, 7.38), (462, 8.13)),
    "SOGB": ((554, 11.09), (207, 3.65), (528, 16.15), (502, 10.88)),
    "SOLIBRA CI": (N, (270, 3.24), (1074, 12.34), (1872, 14.45)),
    "SONATEL": ((150, 9.87), (158, 8.76), (166, 6.90), (174, 6.66)),
    "TOTAL CI": ((176, 8.36), (200, 10.55), (196, 10.87), (140, 5.60)),
    "TOTAL SENEGAL": ((234, 11.85), (208, 8.19), (222, 8.90), (177, 7.68)),
    "TRACTAFRIC MOTORS CI": ((224, 5.34), (183, 5.73), (182, 9.59), (184, 8.36)),
    "VIVO ENERGY CI": ((53, 6.16), (57, 7.60), (75, 9.49), (85, 9.67)),
}


def lignes() -> list[dict]:
    return [dict(key=hashlib.sha256(f"{soc}|{an}".encode()).hexdigest(), company=soc, year=an, amount=float(v[0]), yield_pct=v[1])
            for soc, vals in DONNEES.items() for an, v in zip(ANNEES, vals) if v is not None]


def appliquer(db, apply: bool) -> dict:
    code_to = {c: t for c, t in db.execute(select(Instrument.code, Instrument.ticker)).all()}
    connus = {d.key: d for d in db.scalars(select(Dividend))}
    res = {"nouvelles": 0, "revisees": 0, "identiques": 0, "non_reconnues": sorted({s for s in DONNEES if not code_to.get(companies.company_to_code(s) or "")})}
    for it in lignes():
        ticker = code_to.get(companies.company_to_code(it["company"]) or "")
        old = connus.get(it["key"])
        if old is None:
            res["nouvelles"] += 1
            if apply:
                db.add(Dividend(**it, ticker=ticker, source="sika_finance"))
        elif (old.amount, old.yield_pct) != (it["amount"], it["yield_pct"]):
            res["revisees"] += 1
            print(f"  révisé : {it['company']} {it['year']} : {old.amount}/{old.yield_pct} -> {it['amount']}/{it['yield_pct']}")
            if apply:
                old.amount, old.yield_pct = it["amount"], it["yield_pct"]
        else:
            res["identiques"] += 1
            if apply and old.ticker is None and ticker:
                old.ticker = ticker
    if apply:
        db.commit()
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if not check_connection():
        raise SystemExit("Base inaccessible : vérifie DATABASE_URL dans .env.")
    with SessionLocal() as db:
        r = appliquer(db, a.apply)
    print(f"{len(lignes())} valeurs lues ({len(DONNEES)} sociétés) : {r['nouvelles']} nouvelles, {r['revisees']} révisées, {r['identiques']} identiques.")
    for s in r["non_reconnues"]:
        print(f"  société sans ticker reconnu : {s!r} (la ligne est gardée, sans ticker)")
    print("Écrit en base." if a.apply else "Simulation : relance avec --apply pour écrire.")


if __name__ == "__main__":
    main()
