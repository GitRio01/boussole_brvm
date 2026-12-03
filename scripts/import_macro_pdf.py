"""Importe dans macro_observations des PDF BCEAO enregistrés à la main (taux directeurs, marché interbancaire).

    python -m scripts.import_macro_pdf --path ..\\BCEAO            # un dossier (tous les .pdf) ou un fichier
    python -m scripts.import_macro_pdf --path fichier.pdf --dry-run
Relançable : une observation (série, date) déjà présente est mise à jour, jamais dupliquée.
Les PDF d'un autre type sont ignorés ; une ligne illisible est comptée mais jamais devinée.
"""
import argparse
from collections import Counter
from pathlib import Path

from app.collectors import bceao_rates
from app.collectors.brvm_docs import extract_text_or_ocr
from app.config import setup_logging
from app.database import SessionLocal
from app.pipeline.loaders import upsert_macro


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--path", required=True)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    root = Path(a.path)
    files = [root] if root.is_file() else sorted(root.rglob("*.pdf"))
    if not files:
        print(f"Aucun PDF trouvé dans {root}")
        return 1
    with SessionLocal() as db:
        for f in files:
            text, _ = extract_text_or_ocr(f.read_bytes())
            kind, parsed = bceao_rates.parse_text(text)
            if not kind:
                print(f"{f.name}: type non reconnu, ignoré")
                continue
            n = 0 if a.dry_run else upsert_macro(db, parsed.rows, doc_url=f.name)
            dates = [r["obs_date"] for r in parsed.rows]
            print(f"{f.name}: {kind}, {len(parsed.rows)} observations ({min(dates)} -> {max(dates)}), "
                  f"{n} nouvelles, {parsed.skipped} lignes ignorées")
            for series, c in sorted(Counter(r["series"] for r in parsed.rows).items()):
                print(f"    {series:36s} {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
