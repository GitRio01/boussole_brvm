r"""Relit en « colonnes séparées » les états financiers déjà collectés (texte pypdf -> texte par coordonnées).

    python -m scripts.reextract_statements              # tous les états dont le texte n'est pas encore au nouveau format
    python -m scripts.reextract_statements --limit 20   # essai sur 20

Retélécharge chaque PDF, remplace le texte du document, puis relancer : python -m scripts.parse_financial_statements
Reprenable : un document déjà converti (texte contenant « ¦ ») est ignoré.
"""
import argparse

from sqlalchemy import select

from app.collectors.brvm_docs import clean_text, statement_text
from app.collectors.http import Fetcher
from app.config import setup_logging, settings
from app.database import SessionLocal, check_connection
from app.models import Document


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    fetcher, done, failed = Fetcher(), 0, 0
    with SessionLocal() as db:
        ids = [i for i, t in db.execute(select(Document.id, Document.text).where(Document.doc_type == "etats_financiers"))
               if "¦" not in (t or "")]
        db.commit()
    print(f"{len(ids)} états à relire")
    for n, doc_id in enumerate(ids[: a.limit], 1):
        with SessionLocal() as db:  # session courte : le serveur coupe les connexions inactives pendant les téléchargements
            doc = db.get(Document, doc_id)
            url = doc.url
            db.commit()
        try:
            resp = fetcher.get(url)
            if len(resp.content) > settings.document_max_chars * 100:
                continue
            text, needs_ocr = statement_text(resp.content)
        except Exception as err:  # noqa: BLE001
            failed += 1
            print(f"  échec {url[-60:]} : {str(err)[:80]}")
            continue
        with SessionLocal() as db:
            doc = db.get(Document, doc_id)
            doc.text, doc.needs_ocr = clean_text(text), needs_ocr
            db.commit()
        done += 1
        if n % 20 == 0:
            print(f"  {n}/{len(ids)} relus", flush=True)
    print(f"Terminé : {done} relus, {failed} en échec. Étape suivante : python -m scripts.parse_financial_statements")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
