from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import models
from app.collectors import bonds as bc
from app.database import Base
from app.pipeline import bonds as pipe

LISTING = """<table><thead><tr><th>Code obligation</th><th>Nom</th><th>Date émission</th><th>Date maturité</th>
<th>Cours du jour en valeur</th><th>Coupon Couru</th><th>Dernier paiement (Date/Valeur du coupon)</th></tr></thead><tbody>
<tr><td>BABS.O1</td><td>GSS BAOBAB 6,80% 2024-2029</td><td>25/02/2025</td><td></td><td class="text-right">9 700</td><td>59,54</td><td>24/10/2026 / 318,72</td></tr>
<tr><td>BHB.O1</td><td>BHB 6.25% 2012-2017</td><td>08/02/2013</td><td></td><td>10 000</td><td>1 165,37</td><td>11/10/2015 / 587,50</td></tr>
<tr><td>TPBF.O26</td><td>ETAT DU BURKINA DIASPORA BONDS 6,75% 2026-2031</td><td></td><td></td><td>10 000</td><td></td><td></td></tr>
</tbody></table><table><thead><tr><th>TOP 5</th></tr></thead><tbody><tr><td>BOABF</td><td>7 310</td><td>7,50%</td></tr></tbody></table>"""

PAYMENTS = """<table><thead><tr><th>Emetteur</th><th>Obligation</th><th>Action</th><th>Date de paiement</th><th>Date ex-coupon</th><th>Avis</th></tr></thead><tbody>
<tr><td></td><td>BIDC-EBID 5,90% 2022-2029</td><td></td><td>9 décembre 2026</td><td>8 décembre 2026</td>
<td><a href="/sites/default/files/20261124_-_avis_ndeg344_brvmdg_-_pmt_int._semestriels_et_remb_cap_-_bidc-ebid_590_2022-2029_bidc.o7.pdf">Télécharger</a></td></tr>
<tr><td>TPCI</td><td>TPCI 5,65% 2022-2029</td><td></td><td>13 décembre 2026</td><td>10 décembre 2026</td>
<td><a href="/sites/default/files/20261123_-_avis_ndeg343_brvmdg_-_pmt_int._annuels_-_tpci_565_2022-2029_tpci.o78.pdf">Télécharger</a></td></tr>
<tr><td>X</td><td>Sans avis</td><td></td><td>1 janvier 2027</td><td></td><td></td></tr></tbody></table>"""


def test_nom_taux_et_annees():
    assert bc.parse_bond_name("TPCI 5,65% 2022-2029") == dict(coupon_rate=5.65, issue_year=2022, maturity_year=2029)
    assert bc.parse_bond_name("BHB 6.25% 2012-2017")["coupon_rate"] == 6.25
    assert bc.parse_bond_name("SANS TAUX")["coupon_rate"] is None


def test_nombres_et_dates():
    assert bc.to_number("1 165,37") == 1165.37 and bc.to_number("9 700") == 9700 and bc.to_number("") is None
    assert bc.parse_fr_date("9 décembre 2026") == date(2026, 12, 9)
    assert bc.parse_dmy("31/02/2026") is None


def test_listing_ignore_les_autres_tableaux():
    rows = bc.parse_listing_html(LISTING, "etat")
    assert [r["code"] for r in rows] == ["BABS.O1", "BHB.O1", "TPBF.O26"]
    r = rows[0]
    assert (r["price_value"], r["accrued_coupon"], r["last_coupon_amount"]) == (9700, 59.54, 318.72)
    assert r["last_coupon_date"] == date(2026, 10, 24) and r["coupon_rate"] == 6.8 and r["maturity_year"] == 2029
    assert rows[2]["last_coupon_date"] is None and rows[2]["price_value"] == 10000


def test_avis_code_periodicite_et_type():
    rows = bc.parse_payments_html(PAYMENTS)
    assert len(rows) == 2                                    # la ligne sans PDF est ignorée
    a, b = rows
    assert a["code"] == "BIDC.O7" and a["periodicity"] == "semestriel" and a["repays_capital"] and a["pays_interest"]
    assert a["avis_number"] == 344 and a["payment_date"] == date(2026, 12, 9)
    assert b["code"] == "TPCI.O78" and b["periodicity"] == "annuel" and not b["repays_capital"]


def test_pays_code():
    assert bc.country_from_code("TPCI.O78") == "CI" and bc.country_from_code("CRRH.O9") is None


def test_chargement_idempotent():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    with Session(eng) as db:
        rows = bc.parse_listing_html(LISTING, "etat")
        n1 = pipe.upsert_bonds(db, rows, date(2026, 11, 28))
        n2 = pipe.upsert_bonds(db, rows, date(2026, 11, 28))
        assert n1 == dict(instruments=3, bonds=3, quotes=3, ignores=0)
        assert n2 == dict(instruments=0, bonds=0, quotes=0, ignores=0)
        assert db.scalar(select(models.Instrument).where(models.Instrument.ticker == "TPBF.O26")).country == "BF"
        p = bc.parse_payments_html(PAYMENTS) + [dict(bc.parse_payments_html(PAYMENTS)[0], code="BABS.O1",
                                                      avis_url="https://x/y.pdf")]
        r1 = pipe.upsert_payments(db, p)
        r2 = pipe.upsert_payments(db, p)
        assert r1["nouveaux"] == 3 and r1["rattaches"] == 1 and r2["nouveaux"] == 0
        # une action déjà présente sous le même code n'est jamais transformée en obligation
        db.add(models.Instrument(ticker="SNTS.SN", code="SNTS", instrument_type="action"))
        db.commit()
        n3 = pipe.upsert_bonds(db, [dict(rows[0], code="SNTS.SN")], date(2026, 11, 28))
        assert n3["ignores"] == 1


def test_renommage_des_tables_en_francais():
    from sqlalchemy import inspect, text

    from scripts import renommer_tables as rt

    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE instruments (id INTEGER PRIMARY KEY, ticker TEXT)"))
        c.execute(text("INSERT INTO instruments VALUES (1, 'SNTS.SN')"))
        c.execute(text("CREATE TABLE balance_sheets (id INTEGER PRIMARY KEY)"))
        c.execute(text("CREATE TABLE bilans (id INTEGER PRIMARY KEY)"))       # conflit volontaire
    r = rt.renommer(eng, dry_run=True)
    assert "instruments -> instruments_financiers" in r["renommees"] and "instruments" in inspect(eng).get_table_names()
    r = rt.renommer(eng)
    names = set(inspect(eng).get_table_names())
    assert "instruments_financiers" in names and "instruments" not in names
    assert any("balance_sheets" in x for x in r["conflits"]) and "balance_sheets" in names     # conflit : rien touché
    with eng.connect() as c:
        assert c.execute(text("SELECT ticker FROM instruments_financiers")).scalar() == "SNTS.SN"   # données conservées
    assert rt.renommer(eng)["renommees"] == []                                                   # relançable
    # les noms français du script correspondent exactement à ceux des modèles
    assert set(rt.RENOMMAGES.values()) == set(Base.metadata.tables) - {"documents", "cours_intraday"}   # tables nées en français

