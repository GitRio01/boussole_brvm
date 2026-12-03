r"""Collecte les dividendes publiés sur brvm.org (avis de paiement, tous exercices) et sur Richbourse (année en cours).

    ..\.venv\Scripts\python.exe -m scripts.collecter_dividendes_web            # écrit ../data/raw/dividendes_esv.csv et dividendes_richbourse.csv
    ..\.venv\Scripts\python.exe -m scripts.collecter_dividendes_web --pages 5  # seulement les 5 premières pages de la BRVM

Rien n'est écrit en base. Le script d'extraction (scripts.extraire_dividendes) relit ces CSV, compare chaque montant à Sika
et décide brut ou net ligne par ligne.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path

import pandas as pd

from app.collectors.esv_dividendes import ESV, HORS_SUIVI, RICHBOURSE, parse_esv, parse_richbourse
from app.collectors.http import Fetcher
from app.config import setup_logging

MAX_PAGES = 120


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sortie", default="../data/raw")
    p.add_argument("--pages", type=int, default=MAX_PAGES)
    a = p.parse_args()
    f, sortie = Fetcher(), Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    lignes, vus = [], set()
    for page in range(a.pages):
        url = ESV + (f"?page={page}" if page else "")
        try:
            rows = parse_esv(f.get(url).text, url)
        except Exception as err:  # noqa: BLE001
            print(f"BRVM page {page + 1} : ÉCHEC {err}")
            break
        nouvelles = [r for r in rows if (r["pdf"] or (r["emetteur"], r["exercice"])) not in vus]
        if not nouvelles:
            break
        vus.update(r["pdf"] or (r["emetteur"], r["exercice"]) for r in nouvelles)
        lignes += nouvelles
    df = pd.DataFrame(lignes)
    print(f"BRVM : {len(df)} avis sur {page + 1} page(s) examinée(s).")
    if not df.empty:
        print("  par exercice :", dict(sorted(Counter(df.exercice).items())))
        inc = df[df.ticker.isna() & ~df.emetteur.isin(HORS_SUIVI)]
        print(f"  sans ticker reconnu : {len(inc)} (hors titres non suivis)", dict(Counter(zip(inc.emetteur.fillna("?"), inc.cle.fillna("?")))))
        df.to_csv(sortie / "dividendes_esv.csv", index=False)
    try:
        rb = parse_richbourse(f.get(RICHBOURSE).text, date.today().year)
        pd.DataFrame(rb).to_csv(sortie / "dividendes_richbourse.csv", index=False)
        print(f"Richbourse : {len(rb)} lignes ({date.today().year}).")
    except Exception as err:  # noqa: BLE001
        print(f"Richbourse : ignoré ({err}). Le site refuse les accès automatiques ; la BRVM reste la source principale.")
    print(f"Fichiers dans {sortie.resolve()}")
    return 0 if not df.empty else 1


if __name__ == "__main__":
    raise SystemExit(main())
