"""Importe des pages de rubriques enregistrées à la main (Agence Ecofin) dans la table news_articles.

    python -m scripts.import_html_news --path ..\\BCEAO            # un dossier (tous les .html, sous-dossiers compris)
    python -m scripts.import_html_news --path fichier.html --dry-run
Les fichiers qui ne sont pas des pages de rubrique Ecofin sont ignorés. Relançable : aucun doublon (clé = lien).
"""
import argparse
from pathlib import Path

from app.collectors.ecofin_html import parse_section_page
from app.config import setup_logging
from app.database import SessionLocal
from app.pipeline.loaders import upsert_articles


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--path", required=True)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    root = Path(a.path)
    files = [root] if root.is_file() else sorted(root.rglob("*.htm*"))
    if not files:
        print(f"Aucun fichier HTML trouvé dans {root}")
        return 1
    total = 0
    with SessionLocal() as db:
        for f in files:
            items = parse_section_page(f.read_text(encoding="utf-8", errors="ignore"))
            if not items:
                continue
            n = 0 if a.dry_run else upsert_articles(db, items)
            total += n
            print(f"{f.name}: {len(items)} articles lus, {n} nouveaux")
    print(f"Total : {total} nouveaux articles" + (" (simulation)" if a.dry_run else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
