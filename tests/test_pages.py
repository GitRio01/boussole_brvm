"""Pages Simulation, Secteurs et SGI."""
import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.nlp.companies import COMPANIES
from app.nlp.sectors import SECTORS, SECTOR_OF, sector_of
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from app.routers.simulation import fee_rate, parse_positions
from tests.conftest import synthetic_prices


@pytest.fixture()
def client(db):
    return TestClient(app)


def _seed(db, n=700):
    frames = [synthetic_prices(n, t, seed=i + 1) for i, t in enumerate(["SNTS.SN", "SGBC.CI", "BRVMC"])]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")


def test_every_listed_company_has_one_of_the_seven_sectors():
    assert set(COMPANIES) <= set(SECTOR_OF) and set(SECTOR_OF.values()) <= set(SECTORS)
    assert sector_of("SNTS") == "Télécommunications" and sector_of("BRVMC") is None and len(SECTORS) == 7


def test_parse_positions_and_fees():
    assert parse_positions("SNTS.SN:1000000, snts.sn:500000,SGBC.CI:250000") == [("SNTS.SN", 1_500_000.0), ("SGBC.CI", 250_000.0)]
    for bad in ("", "SNTS.SN", "SNTS.SN:abc", "SNTS.SN:-5", ",".join(f"T{i}.CI:1000" for i in range(16))):
        with pytest.raises(HTTPException):
            parse_positions(bad)
    assert fee_rate(1.0, 0.0) == pytest.approx(0.013) and fee_rate(1.0, 18.0) == pytest.approx((1.18 + 0.3) / 100)


def test_sgi_directory(client):
    d = client.get("/sgi").json()
    assert len(d["sgis"]) >= 30 and {f["rate_pct"] for f in d["common_fees"]} == {0.2, 0.1}
    assert all(s["country_name"] and s["name"] for s in d["sgis"])
    known = [s for s in d["sgis"] if s["conditions"]]
    assert known and all(s["conditions"]["source_url"].startswith("http") for s in known)


def test_sectors(db, client):
    _seed(db)
    d = client.get("/sectors").json()
    names = {s["name"]: s for s in d["sectors"]}
    assert set(names) == {"Télécommunications", "Services financiers"}          # seuls les secteurs ayant des titres
    assert names["Télécommunications"]["titles"][0]["ticker"] == "SNTS.SN" and names["Télécommunications"]["n_titles"] == 1
    assert "perf_1y" in d["reference"] and d["reference"]["perf_1y"] is not None   # BRVM Composite en référence
    assert {"1d", "1w", "1m", "ytd", "10y"} <= set(names["Télécommunications"]["perfs"])
    assert names["Services financiers"]["titles"][0]["name"] == "Société Générale Côte d'Ivoire"


def test_simulation(db, client):
    _seed(db)
    r = client.get("/simulation", params={"positions": "SNTS.SN:2000000,SGBC.CI:1000000", "horizon": 20, "sgi_rate": 1.0})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["budget"] == 3_000_000 and d["fee_rate_pct"] == pytest.approx(1.3)
    assert d["invested"] + d["fees_buy"] + d["cash_left"] == pytest.approx(d["budget"])
    assert 0 <= d["cash_left"] < 2 * max(l["price"] for l in d["lines"]) * 1.1
    assert d["lower"] < d["value_now"] < d["upper"] and d["net_if_sold"] < d["value_now"]
    assert d["breakeven_pct"] == pytest.approx(2.6, abs=0.1)
    assert abs(sum(l["weight"] for l in d["lines"]) - 100) < 1e-6
    hs = [c["horizon"] for c in d["cone"]]
    assert hs == sorted(hs) and hs[-1] == 20
    widths = [c["upper"] - c["lower"] for c in d["cone"]]
    assert widths == sorted(widths)                                    # le cône s'élargit avec l'horizon
    assert d["history"][-1]["value"] == pytest.approx(d["value_now"], rel=1e-9)
    # pas de frais : plus de titres achetés
    free = client.get("/simulation", params={"positions": "SNTS.SN:2000000", "horizon": 20, "sgi_rate": 0}).json()
    assert free["fees_buy"] > 0 and free["fee_rate_pct"] == pytest.approx(0.3)


def test_simulation_errors(db, client):
    _seed(db)
    assert client.get("/simulation", params={"positions": "ZZZZ.SN:1000000"}).status_code == 404
    assert client.get("/simulation", params={"positions": "BRVMC:1000000"}).status_code == 422          # un indice n'est pas achetable
    assert client.get("/simulation", params={"positions": "SNTS.SN:10"}).status_code == 422           # montant < un titre
    assert client.get("/simulation", params={"positions": "SNTS.SN"}).status_code == 422
    assert client.get("/simulation", params={"positions": "SNTS.SN:1000000", "horizon": 3}).status_code == 422


def test_duplicate_columns_across_years_are_dropped():
    from app.pipeline.balance_sheets import harmonize_units
    def rec(y, ta, eq, ni):
        return {"ticker": "X", "year": y, "data": {"total_assets": ta, "equity": eq, "net_income": ni}, "warnings": [], "rank": (0,), "anchored": False}
    recs = [rec(2018, 1000.0, 100.0, 5.0), rec(2019, 1100.0, 110.0, 6.0), rec(2020, 1000.0, 100.0, 5.0)]
    out, sk = harmonize_units(recs)
    assert [r["year"] for r in out] == [2018, 2019]
    assert all("net_income" in r["data"] for r in out)
    recs = [rec(2018, 1000.0, 100.0, 7.0), rec(2019, 1100.0, 110.0, 7.0), rec(2020, 1200.0, 120.0, 8.0)]
    out, _ = harmonize_units(recs)
    assert [("net_income" in r["data"]) for r in out] == [False, False, True]


def test_same_figures_for_two_tickers_keep_the_one_with_coherent_neighbours():
    from app.pipeline.balance_sheets import harmonize_units
    def rec(t, y, ta, eq):
        return {"ticker": t, "year": y, "data": {"total_assets": ta, "equity": eq}, "warnings": [], "rank": (0,), "anchored": False}
    recs = [rec("A", 2007, 11800.0, 3800.0), rec("A", 2008, 14823.0, 4886.0), rec("A", 2010, 17200.0, 5900.0),
            rec("B", 2008, 14823.0, 4886.0), rec("B", 2020, 48000.0, -4000.0)]
    out, sk = harmonize_units(recs)
    assert sorted((r["ticker"], r["year"]) for r in out) == [("A", 2007), ("A", 2008), ("A", 2010), ("B", 2020)]
    recs = [rec("A", 2008, 14823.0, 4886.0), rec("B", 2008, 14823.0, 4886.0)]
    out, _ = harmonize_units(recs)
    assert out == []


def test_doubtful_net_income_dropped():
    from app.pipeline.balance_sheets import harmonize_units

    def rec(year, ni, warn=()):
        return {"ticker": "X.CI", "year": year, "data": {"total_assets": 100000.0, "equity": 20000.0, "net_income": ni},
                "framework": "syscohada", "scope": "social", "ref_ni": None, "from_previous": False, "doc_url": f"u{year}",
                "title": "t", "warnings": list(warn), "evidence": {}, "rank": (0, 0, 0, 0, 0, 0)}
    recs = [rec(2020, 0.0), rec(2021, -528.0, ["net_income: colonnes collées, coupure estimée"]), rec(2022, 1500.0)]
    recs[1]["data"]["total_assets"], recs[2]["data"]["total_assets"] = 105000.0, 110000.0
    out, _ = harmonize_units(recs)
    by = {r["year"]: r["data"] for r in out}
    assert "net_income" not in by[2020] and "net_income" not in by[2021] and by[2022]["net_income"] == 1500.0


def test_sgi_completee_par_annuaire(client, monkeypatch):
    from app.routers import sgi as m
    base = len(m._load()["sgis"])
    ann = [{"nom": "ABCO Bourse", "categorie": "sgi", "pays_code": "SN", "id": "sgi/abco-bourse", "adresse": "Dakar", "telephone": None, "site": "www.abco.sn"},
           {"nom": "SGI PHOENIX CAPITAL MANAGEMENT", "categorie": "sgi", "pays_code": "CI", "id": "sgi/dup"},
           {"nom": "Africaine de Gestion (AGI)", "categorie": "sgi", "pays_code": None, "id": "sgi/agi"}]
    monkeypatch.setattr(m, "_annuaire", lambda: ann)
    d = client.get("/sgi").json()["sgis"]
    assert len(d) == base + 2
    nouv = [s for s in d if s["id"] >= 100]
    assert {s["name"] for s in nouv} == {"ABCO Bourse", "Africaine de Gestion (AGI)"}
    assert all(s["conditions"] is None and s["country_name"] and s["logo_id"] for s in nouv)


def test_sgi_annuaire_complete_sans_faux_doublons(tmp_path, monkeypatch):
    """« SGI Mali » n'est pas « SGI Bénin » ; « Attijari Securities West Africa » n'est pas la Société Générale ; pays lu dans l'adresse."""
    import json

    from app.routers import sgi

    idx = tmp_path / "index.json"
    ent = lambda n, c, a="": {"id": f"sgi/{n}", "categorie": "sgi", "nom": n, "pays_code": c, "adresse": a, "site": None}   # noqa: E731
    idx.write_text(json.dumps({"entites": [ent("SGI MALI S.A", "ML"), ent("SGI TOGO S.A", "TG"), ent("ATTIJARI SECURITIES WEST AFRICA", "CI"),
                                            ent("ORAGROUP SECURITIES", "CI"), ent("ORAGROUP SECURITIES", "CI"), ent("BRIDGE SECURITIES", None, "01 BP 1 Abidjan 01")]}))
    monkeypatch.setattr(sgi, "INDEX_LOGOS", idx)
    data = {"sgis": [{"name": "SGI Bénin SA", "country": "BJ"}, {"name": "Société Générale Capital Securities West Africa", "country": "CI"},
                     {"name": "Oragroup Securities", "country": "CI"}, {"name": "Bridge Securities", "country": "CI"}]}
    noms = [s["name"] for s in sgi._completer(data)["sgis"][4:]]
    assert noms == ["SGI MALI S.A", "SGI TOGO S.A", "ATTIJARI SECURITIES WEST AFRICA"]
    assert sgi._annuaire()[-1]["pays_code"] == "CI"
