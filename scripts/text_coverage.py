r"""Couverture du texte par année : à lancer avant de choisir la période d'étude.

    ..\.venv\Scripts\python.exe -m scripts.text_coverage

« année 0 » = textes sans date de publication (inutilisables pour dater une nouvelle).
"""
from __future__ import annotations

import pandas as pd

from app import models  # noqa: F401
from app.database import SessionLocal
from app.pipeline.coverage import coverage_tables


def main() -> None:
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 30)
    t = coverage_tables(SessionLocal)
    print("Articles par année :\n", t["articles"].to_string(), "\n")
    print("Documents par année :\n", t["documents"].to_string(), "\n")
    print("Documents par année et par type :\n", t["documents_par_type"].to_string())


if __name__ == "__main__":
    main()
