from datetime import datetime

from app.models import Document, NewsArticle
from app.pipeline.coverage import coverage_tables


def test_coverage_counts_by_year_and_undated(db):
    db.add_all([
        NewsArticle(source="s", url="1", content_hash="1", title="a", published_at=datetime(2026, 1, 5), ticker="SNTS.SN"),
        NewsArticle(source="s", url="2", content_hash="2", title="b", published_at=datetime(2025, 3, 1)),
        NewsArticle(source="s", url="3", content_hash="3", title="c", published_at=None),
        Document(source="brvm", doc_type="avis", url="d1", title="x", published_at=datetime(2019, 6, 1), text="t" * 300, ticker="ORAC.CI"),
        Document(source="brvm", doc_type="boc", url="d2", title="y", published_at=datetime(2019, 7, 1), text=""),
    ])
    db.commit()
    from contextlib import contextmanager

    @contextmanager
    def factory():
        yield db

    t = coverage_tables(factory)
    assert t["articles"].loc[2026, "articles"] == 1 and t["articles"].loc[2026, "lies_a_un_titre"] == 1
    assert t["articles"].loc[0, "articles"] == 1                         # sans date -> année 0
    d = t["documents"].loc[2019]
    assert d["documents"] == 2 and d["avec_texte"] == 1 and d["lies_a_un_titre"] == 1
    assert t["documents_par_type"].loc[2019, "avis"] == 1
