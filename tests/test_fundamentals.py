import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.collectors import pipeline
from app.collectors.sika_financials import company_url, parse_financials
from app.main import app
from app.models import CorporateAction, FinancialStatement, Instrument
from app.pipeline.loaders import upsert_financials, upsert_prices
from app.pipeline.validation import clean_prices
from tests.conftest import synthetic_prices

# Même structure que la fiche société de Sika (SNTS.sn, 20/11/2026) : en-tête d'années, libellés en gras, nbsp, virgules.
HTML = """<html><body><table><tr><th></th><th>2021</th><th>2022</th><th>2023</th><th>2024</th><th>2025</th></tr>
<tr><td><b>Chiffre d'affaires</b></td><td>1&nbsp;334&nbsp;874</td><td>1 455 049</td><td>1 620 701</td><td>1 776 443</td><td>1 923 122</td></tr>
<tr><td>Croissance CA</td><td></td><td>9,00%</td><td>11,38%</td><td>9,61%</td><td>8,26%</td></tr>
<tr><td>Résultat net</td><td>252 459</td><td>278 912</td><td>331 748</td><td>393 662</td><td>413 588</td></tr>
<tr><td>Croissance RN</td><td></td><td>10,48%</td><td>18,94%</td><td>18,66%</td><td>5,06%</td></tr>
<tr><td>BNPA</td><td>252,46</td><td>278,90</td><td>331,70</td><td>393,70</td><td>413,59</td></tr>
<tr><td>PER</td><td>14,85</td><td>13,45</td><td>11,31</td><td>9,53</td><td>9,07</td></tr>
<tr><td>Dividende</td><td>140,00</td><td>150,00</td><td>157,50</td><td>165,50</td><td>174,00</td></tr></table></body></html>"""


@pytest.fixture()
def client(db):
    return TestClient(app)


def test_parse_financials_reads_real_layout_and_ignores_growth_and_per():
    rows = parse_financials(HTML)
    assert [r["year"] for r in rows] == [2021, 2022, 2023, 2024, 2025]
    last = rows[-1]
    assert last["revenue"] == 1923122 and last["net_income"] == 413588 and last["eps"] == 413.59 and last["dividend_ps"] == 174.0
    assert rows[0]["revenue"] == 1334874 and rows[0]["revenue_label"] == "Chiffre d'affaires"   # nbsp géré


def test_parse_financials_bank_uses_pnb_and_tolerates_missing_cells():
    html = ("<table><tr><td>Exercice</td><td>2024</td><td>2025</td></tr>"
            "<tr><td>Produit net bancaire</td><td>100 000</td><td>120 000</td></tr>"
            "<tr><td>Résultat net</td><td>30 000</td><td></td></tr><tr><td>Dividende</td><td>-</td><td>500</td></tr></table>")
    rows = parse_financials(html)
    assert rows[1]["revenue"] == 120000 and rows[1]["revenue_label"] == "Produit net bancaire"
    assert rows[1]["net_income"] is None and rows[0]["dividend_ps"] is None and rows[1]["dividend_ps"] == 500


def test_parse_financials_unknown_page_returns_empty():
    assert parse_financials("<html><table><tr><td>rien</td></tr></table></html>") == []
    assert parse_financials("") == []


def test_company_url():
    assert company_url("SNTS.sn") == "https://www.sikafinance.com/marches/societe/SNTS.sn"


def _seed(db, n=300):
    clean, _ = clean_prices(pd.concat([synthetic_prices(n, "SNTS.SN", seed=1), synthetic_prices(n, "BRVMC", seed=2)]))
    upsert_prices(db, clean, "test")


def test_upsert_is_idempotent_and_updates(db):
    _seed(db)
    rows = parse_financials(HTML)
    assert upsert_financials(db, "SNTS.SN", rows) == 5
    assert upsert_financials(db, "SNTS.SN", rows) == 0
    rows[-1]["net_income"] = 400000
    assert upsert_financials(db, "SNTS.SN", rows) == 1
    assert db.query(FinancialStatement).count() == 5


def test_fundamentals_endpoint_computes_ratios(client, db):
    _seed(db)
    upsert_financials(db, "SNTS.SN", parse_financials(HTML))
    j = client.get("/fundamentals/snts.sn").json()
    assert j["available"] and len(j["years"]) == 5
    y25 = j["years"][-1]
    assert y25["net_margin"] == pytest.approx(413588 / 1923122 * 100)
    assert y25["payout"] == pytest.approx(174 / 413.59 * 100)
    assert y25["revenue_growth"] == pytest.approx((1923122 / 1776443 - 1) * 100)
    assert j["years"][0]["revenue_growth"] is None
    assert j["revenue_cagr"] == pytest.approx(((1923122 / 1334874) ** 0.25 - 1) * 100)
    assert j["per"] == pytest.approx(j["last_close"] / 413.59)
    assert j["dividend_yield"] == pytest.approx(174 / j["last_close"] * 100)
    assert j["implied_shares"] == pytest.approx(413588e6 / 413.59, rel=1e-6)
    assert j["market_cap"] == pytest.approx(j["last_close"] * j["implied_shares"] / 1e6)


def test_fundamentals_unavailable_and_unknown(client, db):
    _seed(db)
    j = client.get("/fundamentals/SNTS.SN").json()
    assert j["available"] is False and "financials" in j["hint"]
    assert "indice" in client.get("/fundamentals/BRVMC").json()["hint"].lower()
    assert client.get("/fundamentals/INCONNU").status_code == 404


def test_fundamentals_overview(client, db):
    _seed(db)
    upsert_financials(db, "SNTS.SN", parse_financials(HTML))
    rows = client.get("/fundamentals").json()
    assert len(rows) == 1 and rows[0]["ticker"] == "SNTS.SN" and rows[0]["year"] == 2025 and rows[0]["per"] > 0


def test_history_is_adjusted_for_splits_by_default(client, db):
    _seed(db)
    inst = db.query(Instrument).filter_by(ticker="SNTS.SN").one()
    raw = client.get("/stocks/SNTS.SN/history", params={"limit": 300, "adjusted": "false"}).json()
    split_day = raw[150]["session_date"]
    db.add(CorporateAction(instrument_id=inst.id, action_date=pd.Timestamp(split_day).date(), kind="split", ratio=10.0))
    db.commit()
    adj = client.get("/stocks/SNTS.SN/history", params={"limit": 300}).json()
    assert adj[0]["close"] == pytest.approx(raw[0]["close"] / 10) and adj[-1]["close"] == raw[-1]["close"]
    assert adj[0]["volume"] == raw[0]["volume"] * 10
    assert client.get("/stocks/SNTS.SN/history", params={"limit": 300, "adjusted": "false"}).json()[0]["close"] == raw[0]["close"]


def test_financials_step_with_fake_fetcher(db, monkeypatch):
    _seed(db)
    monkeypatch.setattr("app.collectors.prices.sika_ticker_for", lambda t: t.split(".")[0] + ".sn")

    class Resp:
        text = HTML

    class Fetcher:
        urls = []

        def get(self, url):
            self.urls.append(url)
            return Resp()

    f = Fetcher()
    n, msg = pipeline.step_financials(db, {"fetcher": f, "dry_run": False})
    assert n == 1 and "1 sociétés" in msg and f.urls == ["https://www.sikafinance.com/marches/societe/SNTS.sn"]   # l'indice est ignoré
    assert db.query(FinancialStatement).count() == 5
    Resp.text = "<html></html>"
    with pytest.raises(RuntimeError):
        pipeline.step_financials(db, {"fetcher": f, "dry_run": False})
    assert "financials" in pipeline.RUNNERS and "financials" not in pipeline.STEPS   # à la demande, pas quotidien


def test_dividends_table_fills_missing_dividend_per_share(db):
    from app.models import Dividend
    from app.routers.fundamentals import build_years, dividend_map
    from app.models import FinancialStatement
    db.add_all([Dividend(key="a", company="SUCRIVOIRE", ticker="SCRC.CI", year=2024, amount=15.0),
                Dividend(key="b", company="SUCRIVOIRE", ticker=None, year=2023, amount=10.0),
                Dividend(key="c", company="SUCRIVOIRE", ticker="SCRC.CI", year=2021, amount=99.0)])
    db.commit()
    divs = dividend_map(db, {"SCRC": "SCRC.CI"})
    assert divs["SCRC.CI"][2024] == 15.0 and divs["SCRC.CI"][2023] == 10.0      # le 2e est rattaché par le nom de société
    rows = [FinancialStatement(ticker="SCRC.CI", year=2021, net_income=1.0, eps=5.0, dividend_ps=4.0),
            FinancialStatement(ticker="SCRC.CI", year=2024, net_income=1.0, eps=5.0, dividend_ps=None)]
    ys = {y.year: y for y in build_years(rows, divs["SCRC.CI"])}
    assert ys[2021].dividend_ps == 4.0 and ys[2024].dividend_ps == 15.0 and ys[2024].payout == 300.0   # la fiche chiffrée l'emporte
