r"""Les cours d'hier et d'aujourd'hui sont-ils arrivés en base ?

    ..\.venv\Scripts\python.exe -m scripts.check_collection

Affiche, pour chaque jour ouvré récent, le nombre de lignes de cours, la dernière exécution de chaque étape de
collecte et la date des dernières actualités / séries BCEAO. La séance du jour ne se collecte qu'APRÈS sa clôture.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from app import models  # noqa: F401
from app.database import SessionLocal
from app.pipeline.health import collection_health, missing_sessions


def main() -> None:
    pd.set_option("display.width", 200)
    h = collection_health(SessionLocal)
    print("Cours par jour ouvré (lignes en base) :")
    for r in h["calendrier"].itertuples():
        marque = "OK " if r.lignes else ("-- " if r.jour < date.today() else "   ")
        note = "" if r.lignes else ("  aucun cours (jour férié ou collecte manquée ?)" if r.jour < date.today() else "  séance du jour : collecte après la clôture")
        print(f"  {marque}{r.jour:%a %d/%m/%Y}  {r.lignes:4d}{note}")
    print(f"\nDernier cours en base : {h['dernier_cours']}")
    print(f"Dernière actualité    : {h['derniere_actualite']}")
    print(f"Dernière série BCEAO  : {h['derniere_macro']}")
    print("\nDernière exécution de chaque étape :")
    print(h["dernieres_executions"].to_string(index=False))
    manq = missing_sessions(h["calendrier"])
    if manq:
        print("\nJours sans cours : " + ", ".join(f"{d:%d/%m}" for d in manq)
              + "\nSi ce ne sont pas des jours fériés, rattraper : ..\\.venv\\Scripts\\python.exe -m scripts.collect_daily --steps prices")


if __name__ == "__main__":
    main()
