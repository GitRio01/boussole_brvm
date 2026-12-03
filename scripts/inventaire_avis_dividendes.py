r"""Combien d'avis de paiement de dividendes avons-nous déjà dans la table `documents` (et depuis quand) ?

    ..\.venv\Scripts\python.exe -m scripts.inventaire_avis_dividendes

Compte, par type de document et par année de publication, les documents dont le titre ou le texte parle de dividende, puis
montre quelques exemples (titre, société, date, extrait du montant) : de quoi décider d'extraire montants et dates de paiement.
"""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import or_, select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import Document


def main() -> int:
    setup_logging()
    with SessionLocal() as db:
        total = db.query(Document).count()
        docs = list(db.scalars(select(Document).where(or_(Document.title.ilike("%dividende%"), Document.text.ilike("%dividende%"))).order_by(Document.published_at)))
        par_titre = [d for d in docs if re.search(r"dividende", d.title or "", re.I)]
    print(f"{total} documents en base ; {len(docs)} mentionnent « dividende » ({len(par_titre)} dans le titre).\n")
    print("Par type :", dict(Counter(d.doc_type for d in docs)))
    print("Par année (titre) :", dict(sorted(Counter(d.published_at.year for d in par_titre if d.published_at).items())))
    print("Avec ticker :", sum(1 for d in par_titre if d.ticker), "/", len(par_titre), "| sans texte (OCR) :", sum(1 for d in par_titre if not d.text))
    print("\nExemples (titre dans le titre) :")
    for d in par_titre[:: max(1, len(par_titre) // 12)][:12]:
        m = re.search(r"(\d[\d\s.,]{2,})\s*(?:FCFA|F\s*CFA|francs)", d.text or "", re.I)
        print(f"  {d.published_at.date() if d.published_at else '—'} | {d.doc_type:<18} | {d.ticker or '—':<9} | {(d.title or '')[:80]} | {m.group(0)[:30] if m else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
