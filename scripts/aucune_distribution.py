"""Enregistre les exercices pour lesquels un document officiel de la BRVM dit expressément qu'AUCUN dividende n'est distribué.
Ils entrent dans `dividendes_verses` avec un dividende de 0 : la simulation sait alors « zéro, d'après le document » et n'affiche plus
l'avertissement « dividende inconnu ». Un exercice pour lequel Sika ou une fiche donne un montant > 0 n'est JAMAIS écrasé (conflit signalé).

Usage : python -m scripts.aucune_distribution            (aperçu)
        python -m scripts.aucune_distribution --ecrire
"""
from __future__ import annotations

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import setup_logging
from app.database import SessionLocal
from app.models import PaidDividend
from app.routers.fundamentals import dividend_map

B = "https://www.brvm.org/sites/default/files/"
# (ticker, exercice, document, extrait qui le prouve)
ENTREES = [
    ("ORGT.TG", 2021, B + "20220510_-_avis_de_convocation_-_assemblee_generale_mixte_-_oragroup_tg.pdf", "« Distribution de dividendes : pas de distribution de dividendes » (AG du 10/05/2022)"),
    ("ORGT.TG", 2023, B + "20240610_-_avis_de_convocation_-_assemblee_generale_mixte_-_oragroup_tg.pdf", "« Distribution de dividendes : pas de distribution de dividendes » (AG du 10/06/2024)"),
    ("ORGT.TG", 2025, B + "20260703_-_avis_de_convocation_et_projet_de_resolution_-_assemblee_generale_mixte_-_oragroup_tg.pdf", "« aucune distribution de dividendes n'est effectuée au titre de l'exercice 2025 » (perte)"),
    ("FTSC.CI", 2021, B + "20220531_-_avis_de_convocation_-_assemblee_generale_ordinaire_-_filtisac_ci.pdf", "Perte nette de l'exercice (1 276 336 172) FCFA, ligne « Dividendes bruts » vide"),
    ("FTSC.CI", 2022, B + "20230602_-_projet_de_resolutions_-_assemblee_generale_ordinaire_-_filtisac_ci.pdf", "Bénéfice 153 483 280 FCFA intégralement porté au report à nouveau, ligne « Dividendes bruts » vide"),
    ("SEMC.CI", 2022, B + "eviosys_packaging_siem_avis_de_convocation_-_assemblee_generale_ordinaire_exercice_2022.pdf", "« Distribution de dividendes 0 FCFA » (exercice 2022 d'après le titre du document)"),
    ("SEMC.CI", 2023, B + "20241216_-_avis_de_convocation_-_assemblee_generale_ordinaire_-_eviosys_packaging_siem_ci.pdf", "« Distribution de dividendes 0 FCFA » ; report à nouveau antérieur = résultat distribuable de l'AG précédente (exercices consécutifs)"),
    ("SEMC.CI", 2024, B + "20251216_-_avis_de_convocation_-_assemblee_generale_ordinaire_-_eviosys_packaging_siem_ci_0.pdf", "« Distribution de dividendes 0 FCFA » ; même chaîne de report à nouveau"),
]


def ecrire_aucune(db: Session, entrees=ENTREES, ecrire: bool = True) -> tuple[list, list]:
    """Écrit les exercices sans distribution. Retourne (écrits, conflits)."""
    ref = dividend_map(db, avec_documents=False)     # Sika (tableau + fiches) : un montant > 0 l'emporte toujours
    ecrits, conflits = [], []
    for t, exo, url, preuve in entrees:
        connu = ref.get(t, {}).get(exo)
        if connu is not None and connu > 0:
            conflits.append((t, exo, connu, preuve))
            continue
        if ecrire:
            key = f"{t}|{exo}"
            ligne = db.scalar(select(PaidDividend).where(PaidDividend.key == key)) or PaidDividend(key=key, ticker=t, year=exo)
            ligne.net_per_share, ligne.gross_per_share, ligne.scale_factor, ligne.scale_status = 0.0, 0.0, 1, "aucune"
            ligne.source, ligne.doc_url = "ag", url
            db.add(ligne)
        ecrits.append((t, exo, preuve))
    if ecrire:
        db.commit()
    return ecrits, conflits


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ecrire", action="store_true")
    a = p.parse_args()
    with SessionLocal() as db:
        ecrits, conflits = ecrire_aucune(db, ecrire=a.ecrire)
    for t, exo, preuve in ecrits:
        print(f"  {t} {exo} : aucune distribution  <- {preuve}")
    for t, exo, connu, preuve in conflits:
        print(f"  CONFLIT {t} {exo} : Sika/fiche donne {connu} > 0, non écrasé ({preuve})")
    print(f"{len(ecrits)} exercice(s) {'écrit(s)' if a.ecrire else 'à écrire (relancer avec --ecrire)'}, {len(conflits)} conflit(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
