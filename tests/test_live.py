from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.collectors.live import close_session, parse_all, parse_indices, parse_quotes, save_snapshot
from app.main import app
from app.models import Instrument, IntradayQuote, MarketPrice

# Lignes réelles de la page Sika /marches/aaz (02/12/2026) : lien, nom, ouverture, haut, bas, volume, XOF, dernier, variation
LIGNES = [
    ("SDSC.ci", "AFRICA GLOBAL&nbsp;LOGISTICS", "2&nbsp;455", "2&nbsp;500", "2&nbsp;455", "2&nbsp;557", "6&nbsp;392&nbsp;500", "2&nbsp;500", "-1.19%"),
    ("SNTS.sn", "SONATEL", "3&nbsp;750", "3&nbsp;950", "3&nbsp;750", "105&nbsp;021", "414&nbsp;832&nbsp;950", "3&nbsp;950", "7.34%"),
    ("SVOC.ci", "MOVIS CI", "2&nbsp;395", "2&nbsp;395", "2&nbsp;395", "0", "0", "2&nbsp;395", "0.00%"),
]


INDICES = ('<tr><th>Nom</th></tr>'
           '<tr><td><a href="/marches/cotation_BRVMC">BRVM COMPOSITE</a></td><td>480.43</td><td>480.43</td><td>480.43</td><td>481.10</td><td><span>2.49%</span></td></tr>'
           '<tr><td><a href="/marches/cotation_BRVM-CB">BRVM - CONSOMMATION DE BASE</a></td><td>244.23</td><td>244.23</td><td>244.23</td><td>244.23</td><td>239.58%</td></tr>'
           '<tr><td><a href="/marches/cotation_BRVMTR">BRVM - TRANSPORT</a></td><td>370.83</td><td>370.83</td><td>370.83</td><td>370.83</td><td>0.33%</td></tr>')


def page(lignes=LIGNES):
    # même ordre de colonnes que la page : ouverture, haut, bas, volume titres, volume XOF, dernier, variation
    tr = "".join(f'<tr><td class="allf"><a href="/marches/cotation_{l[0]}">{l[1]}</a></td><td>{l[2]}</td><td>{l[3]}</td><td>{l[4]}</td>'
                 f"<td>{l[5]}</td><td>{l[6]}</td><td><b>{l[7]}</b></td><td>{l[8]}</td></tr>" for l in lignes)
    return f'<table id="tabQuotes2">{INDICES}</table><table id="tblShare"><tr><th>Nom</th></tr>{tr}</table>'


@pytest.fixture()
def client(db):
    return TestClient(app)


def _seed(db):
    for t, code in (("SDSC.CI", "SDSC"), ("SNTS.SN", "SNTS")):
        db.add(Instrument(ticker=t, code=code, instrument_type="action"))
    db.commit()


def test_parse_quotes_lit_la_page_reelle():
    q = parse_quotes(page())
    assert [x["ticker"] for x in q] == ["SDSC.CI", "SNTS.SN", "SVOC.CI"]
    s = q[1]
    assert s["last"] == 3950 and s["open"] == 3750 and s["high"] == 3950 and s["low"] == 3750
    assert s["volume"] == 105021 and s["variation"] == pytest.approx(7.34) and q[0]["variation"] == pytest.approx(-1.19)
    assert parse_quotes("<html>autre page</html>") == []


def test_instantanes_seulement_si_changement_et_api(client, db):
    _seed(db)
    q = parse_quotes(page())
    assert save_snapshot(db, q, datetime(2026, 12, 2, 9, 5)) == 2            # SVOC n'est pas en base : ignoré
    assert save_snapshot(db, q, datetime(2026, 12, 2, 9, 5, 30)) == 0         # rien n'a changé
    q2 = parse_quotes(page([("SNTS.sn", "SONATEL", "3 750", "3 950", "3 750", "106 000", "0", "3 960", "7.45%")]))
    assert save_snapshot(db, q2, datetime(2026, 12, 2, 9, 6)) == 1
    j = client.get("/stocks/SNTS.SN/intraday").json()
    assert j["date"] == "2026-12-02" and [p["last"] for p in j["points"]] == [3950, 3960]
    live = client.get("/live").json()
    assert live["quotes"]["SNTS.SN"]["last"] == 3960 and live["quotes"]["SDSC.CI"]["last"] == 2500


def test_cloture_ecrit_la_seance(db):
    _seed(db)
    n = close_session(db, parse_quotes(page()), datetime(2026, 12, 2).date())
    assert n == 2
    r = db.execute(select(MarketPrice.close, MarketPrice.volume, MarketPrice.source).join(Instrument)
                   .where(Instrument.ticker == "SNTS.SN")).one()
    assert r.close == 3950 and r.volume == 105021 and r.source == "sika_live"


def test_cloture_renseigne_la_variation(db):
    """La séance écrite à la clôture porte sa variation (clôture / clôture précédente), sinon « — » dans les tableaux."""
    _seed(db)
    iid = db.execute(select(Instrument.id).where(Instrument.ticker == "SNTS.SN")).scalar_one()
    db.add(MarketPrice(instrument_id=iid, session_date=date(2026, 12, 1), open=3700, high=3700, low=3700, close=3700, volume=10, source="sika_api"))
    db.commit()
    close_session(db, parse_quotes(page()), date(2026, 12, 2))
    v = db.execute(select(MarketPrice.variation).where(MarketPrice.instrument_id == iid, MarketPrice.source == "sika_live")).scalar_one()
    assert v == pytest.approx(7.34)          # la variation de Sika (cours de référence de la bourse)


def test_seance_du_jour_reecrite_a_chaque_releve(db):
    """Une seule ligne par titre et par jour : chaque relevé écrase la précédente (dernière valeur) avec sa variation."""
    _seed(db)
    iid = db.execute(select(Instrument.id).where(Instrument.ticker == "SNTS.SN")).scalar_one()
    db.add(MarketPrice(instrument_id=iid, session_date=date(2026, 12, 1), open=3700, high=3700, low=3700, close=3700, volume=10, source="sika_api"))
    db.commit()
    close_session(db, parse_quotes(page()), date(2026, 12, 2))
    q2 = parse_quotes(page([("SNTS.sn", "SONATEL", "3 750", "3 990", "3 750", "106 000", "0", "3 980", "7.45%")]))
    close_session(db, q2, date(2026, 12, 2))
    rows = db.execute(select(MarketPrice.close, MarketPrice.variation).where(MarketPrice.instrument_id == iid, MarketPrice.session_date == date(2026, 12, 2))).all()
    assert len(rows) == 1 and rows[0].close == 3980 and rows[0].variation == pytest.approx(7.45)


def test_live_indique_si_la_seance_est_en_cours(client, db):
    _seed(db)
    q = parse_quotes(page())
    save_snapshot(db, q, datetime(2026, 12, 2, 10, 0))
    j = client.get("/live").json()
    assert j["en_cours"] is False and j["date"] == "2026-12-02"      # séance passée : la base fait foi


def test_indices_lus_et_variation_recalculee(client, db):
    from datetime import date
    _seed(db)
    c = Instrument(ticker="BRVMC", code="BRVMC", instrument_type="indice")
    db.add(c); db.commit()
    db.add(MarketPrice(instrument_id=c.id, session_date=date(2026, 12, 1), open=470, high=470, low=470, close=470.0, volume=0, source="x"))
    db.commit()
    idx = parse_indices(page())
    assert [i["ticker"] for i in idx] == ["BRVMC", "BRVM-CB"]            # l'ancien indice figé (BRVMTR) est ignoré
    assert idx[0]["last"] == 481.10 and idx[1]["variation"] is None       # variation de Sika (+239 %) non reprise
    assert len(parse_all(page())) == 5
    save_snapshot(db, parse_all(page()), datetime(2026, 12, 2, 9, 5))
    live = client.get("/live").json()["quotes"]
    assert live["BRVMC"]["last"] == 481.10 and live["BRVMC"]["variation"] == pytest.approx(2.36)   # 481.10/470 - 1


def test_titre_sans_cotation_du_jour_garde_pas_la_seance_d_hier(client, db):
    """Tant qu'un titre n'a pas coté, Sika réaffiche la séance d'hier (variation, ouverture, volume) : rien ne doit être enregistré."""
    from datetime import date
    _seed(db)
    for iid in db.execute(select(Instrument.id)).scalars():
        db.add(MarketPrice(instrument_id=iid, session_date=date(2026, 12, 2), open=2180, high=2180, low=2165, close=2165.0, volume=1000, source="x"))
    db.commit()
    perime = dict(ticker="SDSC.CI", name="x", open=2180, high=2180, low=2165, volume=1000, last=2165, variation=-7.28)
    coteur = dict(ticker="SNTS.SN", name="y", open=2165, high=2200, low=2165, volume=50, last=2200, variation=1.62)
    assert save_snapshot(db, [perime, coteur], datetime(2026, 12, 3, 9, 43)) == 1          # seul SNTS a vraiment coté
    q = client.get("/live").json()["quotes"]
    assert list(q) == ["SNTS.SN"] and q["SNTS.SN"]["last"] == 2200
    # lignes périmées déjà enregistrées par une version précédente : masquées à la lecture et sans clôture à la fermeture
    sdsc = db.scalar(select(Instrument.id).where(Instrument.ticker == "SDSC.CI"))
    db.add(IntradayQuote(instrument_id=sdsc, quoted_at=datetime(2026, 12, 3, 9, 44), last=2165, open=2180, high=2180, low=2165, volume=1000, variation=-7.28))
    db.commit()
    assert list(client.get("/live").json()["quotes"]) == ["SNTS.SN"]
    assert client.get("/stocks/SDSC.CI/intraday").json()["points"] == []
    assert close_session(db, [perime, coteur], date(2026, 12, 3)) == 1
