"""Collecte les obligations cotées à la BRVM (cotations du jour + avis de paiement des coupons).

    python -m scripts.collect_bonds                         # cotations du jour + tous les avis de paiement
    python -m scripts.collect_bonds --payments-pages 5      # seulement les 5 pages d'avis les plus récentes
    python -m scripts.collect_bonds --no-payments           # cotations seules (à lancer chaque jour)
    python -m scripts.collect_bonds --dry-run               # n'écrit rien en base
    python -m scripts.collect_bonds --read-avis 2           # affiche le texte de 2 avis PDF (pour caler l'extraction des montants)
Relançable : aucune ligne n'est dupliquée.
"""
import argparse
from collections import Counter

from app.collectors import bonds as bc
from app.collectors.brvm_docs import extract_text_or_ocr
from app.collectors.http import Fetcher
from app.config import setup_logging
from app.database import SessionLocal
from app.pipeline import bonds as pipe


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--payments-pages", type=int, default=0, help="nombre de pages d'avis à lire (0 = toutes)")
    p.add_argument("--no-payments", action="store_true")
    p.add_argument("--read-avis", type=int, default=0, help="affiche le texte des N premiers avis (diagnostic)")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    f = Fetcher()

    rows: list[dict] = []
    for cat, url in bc.LISTINGS.items():
        got = bc.parse_listing_html(f.get(url).text, cat)
        print(f"{cat:9s}: {len(got)} obligations")
        rows += got
    uniq: dict[str, dict] = {}
    for r in rows:                               # une obligation peut figurer dans deux listes : la première catégorie gagne
        uniq.setdefault(r["code"], r)
    rows = list(uniq.values())
    print(f"Total : {len(rows)} obligations distinctes, {Counter(r['coupon_rate'] is None for r in rows)[True]} sans taux lisible")

    pays: list[dict] = []
    if not a.no_payments or a.read_avis:
        page = 0
        while True:
            got = bc.parse_payments_html(f.get(f"{bc.PAYMENTS}?page={page}").text)
            if not got:
                break
            pays += got
            page += 1
            if a.payments_pages and page >= a.payments_pages:
                break
        print(f"Avis de paiement : {len(pays)} sur {page} pages, {sum(1 for x in pays if x['code'])} avec code lisible")

    for r in pays[:a.read_avis]:
        text, ocr_manquant = extract_text_or_ocr(f.get(r["avis_url"]).content)
        print(f"\n===== {r['avis_url'].rsplit('/', 1)[-1]} (ocr manquant={ocr_manquant}) =====\n{(text or '')[:1800]}")

    if a.dry_run:
        print("--dry-run : rien écrit.")
        return 0
    with SessionLocal() as db:
        print("Obligations :", pipe.upsert_bonds(db, rows))
        if pays:
            print("Avis        :", pipe.upsert_payments(db, pays))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
