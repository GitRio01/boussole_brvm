from sqlalchemy import select

from app.models import Dividend, Instrument
from scripts.ajouter_dividendes import DONNEES, appliquer, lignes


def test_forme_des_donnees():
    assert all(len(v) == 4 for v in DONNEES.values())
    assert len(lignes()) == 141
    assert len({l["key"] for l in lignes()}) == len(lignes())


def test_ajout_idempotent_et_revision(db):
    db.add(Instrument(ticker="SNTS.SN", code="SNTS", instrument_type="action")); db.commit()
    r = appliquer(db, True)
    assert r["nouvelles"] == len(lignes())
    assert appliquer(db, True) == {**r, "nouvelles": 0, "revisees": 0, "identiques": len(lignes())}
    d = db.scalar(select(Dividend).where(Dividend.company == "SONATEL", Dividend.year == 2025))
    assert d.amount == 174 and d.ticker in (None, "SNTS.SN")
    d.amount = 1; db.commit()
    assert appliquer(db, True)["revisees"] == 1
