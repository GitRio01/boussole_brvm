"""Lit par OCR les documents PDF déjà enregistrés sans texte (needs_ocr = true).

    python -m scripts.ocr_pending                 # tous
    python -m scripts.ocr_pending --limit 50      # 50 documents (l'OCR est lent : ~5-30 s par PDF)
    python -m scripts.ocr_pending --retry-short 1500   # relit aussi les PDF déjà lus mais au texte très court
                                                       # (scans mal lus : <1500 caractères), --title-like "%financ%"
Avec --retry-short, le nouveau texte ne remplace l'ancien que s'il est plus long et de meilleure qualité.
Reprenable : un document traité n'est plus sélectionné. Les PDF protégés par mot de passe ou corrompus
restent à needs_ocr = true et sont comptés « sans texte exploitable » à chaque passage.
Nécessite pymupdf, pytesseract et Tesseract (voir app/collectors/ocr.py).
Une session base de données courte par document : la connexion n'est jamais gardée pendant l'OCR.
"""
import argparse
import hashlib
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.collectors import ocr
from app.collectors.brvm_docs import extract_text_or_ocr
from app.collectors.http import Fetcher
from app.config import setup_logging
from app.database import SessionLocal
from app.models import Document

log = logging.getLogger("ocr_pending")


def _with_retry(fn, tries: int = 3):
    """Exécute fn(db) dans une session neuve ; si la connexion a été coupée par le serveur, recommence."""
    for attempt in range(1, tries + 1):
        try:
            with SessionLocal() as db:
                return fn(db)
        except DBAPIError as err:
            if attempt == tries or not err.connection_invalidated:
                raise
            log.warning("Connexion base coupée, nouvel essai %d/%d", attempt + 1, tries)


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--retry-short", type=int, default=None, metavar="N",
                   help="relire aussi les documents déjà lus dont le texte fait moins de N caractères")
    p.add_argument("--title-like", default=None, help="filtre SQL LIKE sur le titre (ex. '%%financ%%')")
    a = p.parse_args()
    if not ocr.ocr_available():
        print("OCR indisponible : installer pymupdf, pytesseract et Tesseract (langue française). Voir app/collectors/ocr.py.")
        return 2
    fetcher, done, failed = Fetcher(), 0, 0
    def pick(db):
        cond = Document.needs_ocr.is_(True)
        if a.retry_short:
            cond = cond | (func.length(func.coalesce(Document.text, "")) < a.retry_short)
        q = select(Document.id).where(cond)
        if a.title_like:
            q = q.where(Document.title.ilike(a.title_like))
        return list(db.scalars(q.order_by(Document.id).limit(a.limit)))

    ids = _with_retry(pick)
    print(f"{len(ids)} document(s) à lire par OCR")
    for i, doc_id in enumerate(ids, 1):
        url = _with_retry(lambda db: db.scalar(select(Document.url).where(Document.id == doc_id)))
        try:
            data = fetcher.get(url).content
            text, missing = extract_text_or_ocr(data)       # long : aucune connexion base ouverte pendant ce temps
        except Exception as err:  # noqa: BLE001
            log.warning("%s : %s", url, err)
            failed += 1
            continue
        if text and not missing:
            def save(db, doc_id=doc_id, text=text, data=data):
                doc = db.get(Document, doc_id)
                if not doc.needs_ocr and doc.text:          # relecture : on ne dégrade jamais un texte existant
                    if len(text) <= len(doc.text) or ocr.text_quality(text) < ocr.text_quality(doc.text):
                        return
                doc.text, doc.needs_ocr, doc.content_hash = text.replace("\x00", ""), False, hashlib.sha256(data).hexdigest()
                db.commit()
            _with_retry(save)
            done += 1
        else:
            failed += 1
        if i % 10 == 0:
            print(f"  {i}/{len(ids)} traités ({done} lus)")
    print(f"Terminé : {done} lus, {failed} sans texte exploitable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
