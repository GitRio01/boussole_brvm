"""Relit par OCR « tableau » (colonnes conservées, 400 dpi) les états financiers dont le texte n'a pas pu être exploité.

    python -m scripts.reocr_statements --limit 5 --dry-run       # essai sans écrire en base
    python -m scripts.reocr_statements                           # les ~155 documents au texte OCR brouillé
    python -m scripts.reocr_statements --all --dpi 500           # tous les échecs exportés

Entrée : le fichier produit par `scripts.export_failed_statements` (--src). Le nouveau texte n'est enregistré que si le lecteur
d'états financiers en tire un bilan complet (total actif + capitaux propres, passif bouclé) : un texte moins bon ne remplace jamais
l'ancien. Nécessite pymupdf, pytesseract et Tesseract (voir app/collectors/ocr.py).
"""
import argparse
import hashlib
import json
import logging
from pathlib import Path

from sqlalchemy import select

from app.collectors import ocr
from app.collectors.financial_statements import parse_statement
from app.config import setup_logging
from app.database import SessionLocal
from app.collectors.http import Fetcher
from app.models import Document

log = logging.getLogger("reocr_statements")


def looks_scanned(rec: dict) -> bool:
    """Texte OCR brouillé : barres « | » en grand nombre et aucune séparation de tableau native, ou texte sans chiffres de bilan."""
    t = rec["text"]
    return (t.count("|") > 20 and t.count("¦") < 5) or rec["bucket"] == "none"


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--src", default="../data/raw/echecs_etats.jsonl")
    p.add_argument("--all", action="store_true", help="tous les documents du fichier, pas seulement ceux au texte OCR brouillé")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--dpi", type=int, default=400)
    p.add_argument("--psm", type=int, default=6, help="mode de segmentation Tesseract (6 = bloc uniforme, 4 = colonnes)")
    p.add_argument("--dump", default=None, metavar="DOSSIER", help="écrit le texte OCR de chaque document (ID.txt) pour l'inspecter")
    p.add_argument("--dry-run", action="store_true", help="ne rien écrire en base")
    a = p.parse_args()
    if not ocr.ocr_available():
        print("OCR indisponible : installer pymupdf, pytesseract et Tesseract (langue française). Voir app/collectors/ocr.py.")
        return 2
    with Path(a.src).open(encoding="utf-8") as fh:      # pas splitlines() : il coupe aussi sur les sauts de page dans les textes
        recs = [json.loads(l) for l in fh if l.strip()]
    recs = [r for r in recs if r.get("url") and "sikafinance.com" not in r["url"] and (a.all or looks_scanned(r))][: a.limit]
    print(f"{len(recs)} document(s) à relire (dpi {a.dpi}, psm {a.psm})")
    fetcher, saved, tried = Fetcher(), 0, 0
    for i, r in enumerate(recs, 1):
        try:
            data = fetcher.get(r["url"]).content
            text = ocr.ocr_pdf_table(data, dpi=a.dpi, psm=a.psm)
        except Exception as err:  # noqa: BLE001
            log.warning("%s : %s", r["url"], err)
            continue
        tried += 1
        if a.dump:
            Path(a.dump).mkdir(parents=True, exist_ok=True)
            (Path(a.dump) / f"{r['id']}.txt").write_text(text, encoding="utf-8")
        res, why = parse_statement(r["title"] or "", text)
        if res is None:
            print(f"  #{r['id']} {r['ticker']} : toujours illisible ({why})")
            continue
        cur = res["current"]
        print(f"  #{r['id']} {r['ticker']} {res['year']} : total actif {cur.get('total_assets'):,.0f}, capitaux propres {cur.get('equity'):,.0f}"
              f" {'; '.join(res['warnings'][:2])}")
        if not a.dry_run:
            with SessionLocal() as db:
                doc = db.get(Document, r["id"])
                doc.text, doc.needs_ocr, doc.content_hash = text.replace("\x00", ""), False, hashlib.sha256(data).hexdigest()
                db.commit()
            saved += 1
        if i % 10 == 0:
            print(f"  {i}/{len(recs)} traités")
    print(f"Terminé : {tried} relus, {saved} enregistrés" + (" (essai, rien écrit)" if a.dry_run else ""))
    if saved:
        print("Relancer ensuite : python -m scripts.parse_financial_statements")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
