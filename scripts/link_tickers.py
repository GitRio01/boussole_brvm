r"""Rattache articles et documents aux titres cotés (étape 4).

    ..\.venv\Scripts\python.exe -m scripts.link_tickers
    ..\.venv\Scripts\python.exe -m scripts.link_tickers --report    # + titres les plus cités et textes sans titre
"""
from __future__ import annotations

import argparse

from sqlalchemy import func, select

from app import models  # noqa: F401
from app.database import Base, SessionLocal, engine
from app.models import Document, NewsArticle, TextMention
from app.pipeline.linking import link_all


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="affiche la couverture par titre et des exemples non liés")
    args = ap.parse_args()
    Base.metadata.create_all(engine)          # crée mentions_textuelles si elle n'existe pas encore
    with SessionLocal() as db:
        def progress(kind, done, total):
            if done == total or done % 1000 < 200:
                print(f"  {kind}s : {done}/{total}", flush=True)

        st = link_all(db, progress)
        print(f"articles  : {st['articles_lies']}/{st['articles']} avec un titre principal")
        print(f"documents : {st['documents_lies']}/{st['documents']} avec un titre principal")
        print(f"citations enregistrées : {st['mentions']}")
        if args.report:
            print("\nTitres les plus cités (articles / documents) :")
            rows = db.execute(select(TextMention.ticker, TextMention.kind, func.count())
                              .where(TextMention.is_main.is_(True)).group_by(TextMention.ticker, TextMention.kind)).all()
            agg: dict[str, dict[str, int]] = {}
            for t, k, n in rows:
                agg.setdefault(t, {})[k] = n
            for t, d in sorted(agg.items(), key=lambda x: -sum(x[1].values()))[:25]:
                print(f"  {t:10} articles {d.get('article', 0):5}  documents {d.get('document', 0):5}")
            print("\nDocuments sans titre principal, par type :")
            for dt, src, n in db.execute(select(Document.doc_type, Document.source, func.count())
                                         .where(Document.ticker.is_(None)).group_by(Document.doc_type, Document.source)
                                         .order_by(func.count().desc())).all():
                print(f"  {src:12} {dt:34} {n:5}")
            print("\nExemples de documents BRVM sans titre (avis, notations) :")
            for dt in ("avis", "notations"):
                for title, in db.execute(select(Document.title).where(Document.ticker.is_(None), Document.source == "brvm",
                                                                      Document.doc_type == dt).limit(6)):
                    print(f"  - [{dt}] {title[:120]}")
            print("\nExemples d'articles sans titre principal :")
            for title, in db.execute(select(NewsArticle.title).where(NewsArticle.ticker.is_(None)).limit(8)):
                print("  -", title[:110])
            print("\nExemples de documents avec société mais sans titre :")
            for title, comp in db.execute(select(Document.title, Document.company)
                                          .where(Document.ticker.is_(None), Document.company.is_not(None)).limit(8)):
                print(f"  - [{comp}] {title[:90]}")


if __name__ == "__main__":
    main()
