import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import settings
from app.main import app
from app.ml.train import train_model
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from tests.conftest import synthetic_prices


@pytest.fixture()
def client(db):
    return TestClient(app)


def _seed(db, n=600):
    frames = [synthetic_prices(n, "SNTS.SN", seed=1), synthetic_prices(n, "BRVMC", seed=2)]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")


def test_health_reports_database(client, db):
    j = client.get("/health").json()
    assert j["status"] == "ok" and j["database"] == "sqlite" and j["prices"] == 0


def test_stocks_and_history_case_insensitive(client, db):
    _seed(db)
    stocks = client.get("/stocks").json()
    assert {s["ticker"] for s in stocks} == {"SNTS.SN", "BRVMC"}
    assert client.get("/stocks", params={"instrument_type": "indice"}).json()[0]["ticker"] == "BRVMC"
    h = client.get("/stocks/snts.sn/history", params={"limit": 50}).json()   # casse libre
    assert len(h) == 50 and h[0]["session_date"] < h[-1]["session_date"]     # ordre croissant
    assert client.get("/stocks/INCONNU/history").status_code == 404
    assert client.get("/stocks", params={"instrument_type": "crypto"}).status_code == 422


def test_predict_requires_model_then_works(client, db, tmp_path, monkeypatch):
    _seed(db)
    monkeypatch.setattr(settings, "model_dir", str(tmp_path))
    assert client.get("/predict/SNTS.SN").status_code == 404          # pas encore de modèle
    train_model(synthetic_prices(600, "SNTS.SN", seed=1), "SNTS.SN", 5, tmp_path)
    r = client.get("/predict/snts.sn", params={"horizon": 5})
    assert r.status_code == 200
    j = r.json()
    assert j["lower_90"] < j["predicted_close"] < j["upper_90"] and "disclaimer" in j


def test_predict_interval_widens_after_company_document(client, db, tmp_path, monkeypatch):
    from app.models import Document
    _seed(db)
    monkeypatch.setattr(settings, "model_dir", str(tmp_path))
    train_model(synthetic_prices(600, "SNTS.SN", seed=1), "SNTS.SN", 5, tmp_path)
    base = client.get("/predict/SNTS.SN").json()
    assert base["recent_documents"] == 0 and base["interval_widened"] is False
    last = pd.Timestamp(base["last_date"]).to_pydatetime()
    db.add(Document(source="brvm", doc_type="convocations_ag", url="u1", title="AG", ticker="SNTS.SN", published_at=last))
    db.add(Document(source="bceao", doc_type="bceao_taux_directeurs", url="u2", title="taux", ticker="SNTS.SN", published_at=last))
    db.commit()
    j = client.get("/predict/SNTS.SN").json()
    assert j["recent_documents"] == 1 and j["interval_widened"] is True          # le document BCEAO ne compte pas
    assert j["predicted_close"] == base["predicted_close"]                        # valeur centrale inchangée
    w0, w1 = base["upper_90"] - base["lower_90"], j["upper_90"] - j["lower_90"]
    assert abs(w1 / w0 - 1.2) < 0.02


def test_news_endpoints_empty_ok(client, db):
    assert client.get("/news").json() == [] and client.get("/news/SNTS.SN").json() == []


def test_alerts_only_recent_company_documents(client, db):
    from datetime import datetime, timedelta

    from app.models import Document
    now = datetime.now()
    db.add_all([
        Document(source="brvm", doc_type="convocations_ag", url="a1", title="AG SNTS", ticker="SNTS.SN", published_at=now - timedelta(days=2)),
        Document(source="brvm", doc_type="notations", url="a2", title="ancienne", ticker="SNTS.SN", published_at=now - timedelta(days=40)),
        Document(source="bceao", doc_type="bceao_taux_directeurs", url="a3", title="taux", ticker="SNTS.SN", published_at=now - timedelta(days=1)),
        Document(source="brvm", doc_type="avis", url="a4", title="sans titre", ticker=None, published_at=now - timedelta(days=1)),
    ])
    db.commit()
    r = client.get("/alerts", params={"days": 7}).json()
    assert [a["title"] for a in r] == ["AG SNTS"]
    assert client.get("/alerts", params={"days": 7, "ticker": "autre"}).json() == []


def test_evaluation_keeps_latest_run_per_ticker_and_counts_wins(client, db):
    from datetime import datetime

    from app.models import ModelRun
    mk = lambda t, skill, when, name="naive": ModelRun(ticker=t, horizon=5, model_name=name, artifact_path="x", skill_vs_naive=skill,
                                                       rmse=1.0, created_at=when)
    db.add_all([mk("A", -0.5, datetime(2026, 1, 1)), mk("A", 0.02, datetime(2026, 2, 1), "xgboost"),
                mk("B", -0.01, datetime(2026, 2, 1))])
    db.commit()
    j = client.get("/evaluation").json()
    assert j["n_models"] == 2 and j["n_beating_naive"] == 1
    assert {i["ticker"]: i["model"] for i in j["items"]} == {"A": "xgboost", "B": "naive"}
    assert "note" in j and j["median_skill"] == pytest.approx(0.005)


def test_canal_route(client, db):
    frames = [synthetic_prices(1100, "SNTS.SN", seed=1), synthetic_prices(300, "COURT.SN", seed=2)]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    j = client.get("/canal/snts.sn").json()
    assert j["ticker"] == "SNTS.SN" and j["scenario_tendance"] is None and "ne prédit pas" in j["avertissement"]
    assert j["serie"]["date"][-1] == j["serie"]["date"][-1] and len(j["serie"]["droite"]) == len(j["serie"]["date"])
    assert j["cone"]["points"] and j["cone"]["niveau"] == 0.8 and isinstance(j["cone"]["fiable"], bool)
    assert client.get("/canal/SNTS.SN", params={"scenario": True}).json()["scenario_tendance"]["droite"] > 0
    assert client.get("/canal/COURT.SN").status_code == 422 and client.get("/canal/INCONNU").status_code == 404


def test_statistiques_route(client, db):
    from app.models import FinancialStatement
    frames = [synthetic_prices(1100, "SNTS.SN", seed=1), synthetic_prices(300, "COURT.SN", seed=2)]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    db.add_all([FinancialStatement(ticker="SNTS.SN", year=a, eps=5.0) for a in (2020, 2021, 2022, 2023)])
    db.commit()
    j = client.get("/statistiques/snts.sn").json()
    assert j["ticker"] == "SNTS.SN" and len(j["zones"]["zones"]) == 6 and len(j["saison"]["mois"]) == 12
    assert j["probas"]["horizons"] and j["niveaux"]["niveaux"] and "ordre" in j["niveaux"]["note"]
    assert isinstance(j["per"]["disponible"], bool)
    assert client.get("/statistiques/COURT.SN").status_code == 422 and client.get("/statistiques/INCONNU").status_code == 404


def test_simulation_rejeu_route(client, db):
    from app.models import Dividend
    frames = [synthetic_prices(1500, "AAAA.CI", seed=1, start="2019-01-02"), synthetic_prices(1500, "BBBB.CI", seed=2, start="2019-01-02")]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    db.add(Dividend(key="k1", company="A", ticker="AAAA.CI", year=2021, amount=20.0))
    db.commit()
    j = client.get("/simulation/rejeu", params={"positions": "AAAA.CI:600000,BBBB.CI:400000", "plan": "mensuel", "reinvestir": True, "annees": 3}).json()
    assert j["choisi"]["plan"] == "mensuel" and j["choisi"]["reinvestir"] is True and j["choisi"]["nb_versements"] == 36
    assert len(j["comparaison"]) == 6 and j["choisi"]["courbe"] and any("BBBB.CI" in w and "Aucun dividende" in w for w in j["warnings"])
    assert j["choisi"]["dividendes_recus"] > 0
    # en mode mensuel, le total saisi (1 000 000) est le montant de CHAQUE versement
    assert abs(j["choisi"]["versement"] - 1_000_000) < 1 and abs(j["budget"] - 36_000_000) < 1
    assert not any("SOUS-ESTIMÉ" in w for w in j["warnings"])        # 3 ans : le dividende de l'exercice 2020 (payé mi-2021) tombe avant le début du rejeu
    j5 = client.get("/simulation/rejeu", params={"positions": "AAAA.CI:600000,BBBB.CI:400000", "plan": "mensuel", "reinvestir": True, "annees": 5}).json()
    assert any("SOUS-ESTIMÉ" in w and "AAAA.CI" in w for w in j5["warnings"])   # 5 ans : il manque des dividendes payés pendant le rejeu
    # un « aucune distribution » prouvé par un document n'est ni un trou ni un avertissement « inconnu »
    from app.models import PaidDividend
    db.add(PaidDividend(key="BBBB.CI|2021", ticker="BBBB.CI", year=2021, net_per_share=0.0, source="ag", scale_status="aucune"))
    db.commit()
    j2 = client.get("/simulation/rejeu", params={"positions": "AAAA.CI:600000,BBBB.CI:400000", "plan": "mensuel", "reinvestir": True, "annees": 3}).json()
    assert not any("Aucun dividende connu pour BBBB.CI" in w for w in j2["warnings"])
    assert client.get("/simulation/rejeu", params={"positions": "AAAA.CI:1000", "plan": "hebdo"}).status_code == 422


def test_dividendes_verses_completent_sika_et_donnent_la_date(client, db):
    from datetime import date

    from app.models import Dividend, PaidDividend
    from app.routers.fundamentals import dividend_dates, dividend_map
    db.add(Dividend(key="k1", company="A", ticker="AAAA.CI", year=2021, amount=20.0))
    db.add_all([PaidDividend(key="AAAA.CI|2021", ticker="AAAA.CI", year=2021, net_per_share=99.0, pay_date=date(2022, 5, 3), source="calendrier"),
                PaidDividend(key="AAAA.CI|2022", ticker="AAAA.CI", year=2022, net_per_share=25.0, source="ag")])
    db.commit()
    assert dividend_map(db)["AAAA.CI"] == {2021: 20.0, 2022: 25.0}      # Sika prioritaire, exercice manquant complété
    assert dividend_dates(db) == {"AAAA.CI": {2021: date(2022, 5, 3)}}


def test_market_resume(client, db):
    from app.models import FinancialStatement
    frames = [synthetic_prices(60, "AAAA.CI", seed=1), synthetic_prices(60, "BBBB.CI", seed=2), synthetic_prices(60, "BRVMC", seed=3)]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    db.add(FinancialStatement(ticker="AAAA.CI", year=2023, net_income=1000.0, eps=100.0))   # 10 M de titres
    db.commit()
    j = client.get("/market/resume").json()
    assert j["date"] and [i["ticker"] for i in j["indices"]] == ["BRVMC"] and {t["ticker"] for t in j["titres"]} == {"AAAA.CI", "BBBB.CI"}
    a = next(t for t in j["titres"] if t["ticker"] == "AAAA.CI")
    assert a["capitalisation"] == pytest.approx(a["cours"] * 1e7) and next(t for t in j["titres"] if t["ticker"] == "BBBB.CI")["capitalisation"] is None
    assert j["valeur_transactions"] == pytest.approx(sum(t["valeur"] for t in j["titres"]))
    assert j["capitalisation_actions"]["nb_societes"] == 1 and j["capitalisation_actions"]["nb_total"] == 2


def test_rendement_courant_et_route_obligations(client, db):
    from datetime import date as d

    from app.models import Bond, BondPayment, BondQuote, Instrument
    from app.routers.bonds import rendement_courant
    assert rendement_courant(10_000, 575, "semestriel") == (11.5, None)
    assert rendement_courant(10_000, 575, None)[0] is None and rendement_courant(None, 575, "annuel")[0] is None
    assert rendement_courant(100, 575, "annuel")[0] is None           # incohérent : jamais affiché
    for i, (code, cat, cours, coupon, per, mat) in enumerate([("TPCI.O1", "etat", 9_800, 280, "semestriel", 2030), ("PRIV.O1", "prive", 10_000, 750, "annuel", 2029),
                                                              ("OLD.O1", "regional", 9_000, 300, "annuel", 2020), ("SANS.O1", "etat", 9_000, None, "annuel", 2031)]):
        ins = Instrument(ticker=code, code=code, instrument_type="obligation", name=code)
        db.add(ins); db.flush()
        b = Bond(instrument_id=ins.id, code=code, name=code, issuer=code.split(".")[0], category=cat, coupon_rate=6.0, maturity_year=mat,
                 periodicity=None if code == "TPCI.O1" else per)
        db.add(b); db.flush()
        db.add(BondQuote(bond_id=b.id, quote_date=d(2026, 11, 27), price_value=cours, last_coupon_amount=coupon))
        if code == "TPCI.O1":                                          # périodicité lue dans l'avis de paiement le plus récent
            db.add(BondPayment(bond_id=b.id, code=code, bond_name=code, avis_url="u1", periodicity="semestriel", payment_date=d(2026, 6, 1)))
    db.commit()
    j = client.get("/obligations").json()
    par = {x["code"]: x for x in j["items"]}
    assert par["TPCI.O1"]["rendement_courant"] == pytest.approx(5.71, abs=0.01) and par["PRIV.O1"]["rendement_courant"] == 7.5
    assert [x["code"] for x in j["items"]][:2] == ["PRIV.O1", "TPCI.O1"]                       # tri par rendement décroissant
    assert par["OLD.O1"]["echue"] and par["OLD.O1"]["rendement_courant"] is None
    assert par["SANS.O1"]["rendement_courant"] is None and "coupon" in par["SANS.O1"]["raison_sans_rendement"]
    assert j["resume"]["tous"]["meilleur"]["code"] == "PRIV.O1" and j["resume"]["etat"]["nb"] == 2 and j["resume"]["etat"]["nb_avec_rendement"] == 1


def test_signaux_et_analyse(client, db):
    frames = [synthetic_prices(900, "AAAA.CI", seed=11, start="2021-01-04"), synthetic_prices(900, "BBBB.CI", seed=12, start="2021-01-04")]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    j = client.get("/signaux", params={"fenetre": 20}).json()
    assert j["nb_titres_analyses"] == 2 and j["horizon"] == 20 and len(j["bilan"]) == 10 and "avertissement" in j
    assert all(s["niveau"] in ("significatif", "non démontré", "contraire", "insuffisant") for s in map(lambda b: b, j["bilan"]))
    a = client.get("/analyse/AAAA.CI").json()
    assert a["disponible"] and a["tendance"]["etat"] in ("haussière", "baissière", "mixte") and a["points"] and a["prix"]["cours"] > 0
    assert a["fondamentaux"] is None and any("chiffres financiers" in p["texte"] for p in a["points"])
    assert client.get("/analyse/INCONNU").status_code == 404



def test_dividend_map_utilise_fiches_chiffrees(db):
    from app.models import FinancialStatement, PaidDividend
    from app.routers.fundamentals import dividend_map
    db.add(FinancialStatement(ticker="ZZZZ.CI", year=2022, dividend_ps=1107.0))
    db.add(PaidDividend(key="p1", ticker="ZZZZ.CI", year=2022, net_per_share=999.0, source="calendrier"))
    db.add(PaidDividend(key="p2", ticker="ZZZZ.CI", year=2021, net_per_share=500.0, source="calendrier"))
    db.commit()
    assert dividend_map(db)["ZZZZ.CI"] == {2022: 999.0, 2021: 500.0}           # documents vérifiés avant la fiche (qui peut donner le brut)
    assert dividend_map(db, avec_documents=False)["ZZZZ.CI"] == {2022: 1107.0}  # référence Sika seule (fiche comprise)


def test_aucune_distribution(db):
    from app.models import FinancialStatement
    from app.routers.fundamentals import dividend_map
    from scripts.aucune_distribution import ecrire_aucune
    db.add(FinancialStatement(ticker="ZZZZ.CI", year=2022, dividend_ps=50.0))
    db.commit()
    entrees = [("ZZZZ.CI", 2021, "http://x", "preuve"), ("ZZZZ.CI", 2022, "http://y", "preuve")]
    ecrits, conflits = ecrire_aucune(db, entrees)
    assert [(t, e) for t, e, _ in ecrits] == [("ZZZZ.CI", 2021)] and [(t, e) for t, e, *_ in conflits] == [("ZZZZ.CI", 2022)]
    assert dividend_map(db)["ZZZZ.CI"] == {2021: 0.0, 2022: 50.0}          # zéro prouvé ; le montant > 0 n'est pas écrasé
    ecrire_aucune(db, entrees)                                              # idempotent
    assert dividend_map(db)["ZZZZ.CI"][2021] == 0.0


def test_rejeu_dates_libres_et_horizon_long(client, db):
    frames = [synthetic_prices(1500, "CCCC.CI", seed=5, start="2019-01-02")]
    clean, _ = clean_prices(pd.concat(frames))
    upsert_prices(db, clean, "test")
    db.commit()
    r = client.get("/simulation/rejeu", params={"positions": "CCCC.CI:100000", "plan": "mensuel", "debut": "2022-03-01", "fin": "2023-03-01"}).json()
    c = r["choisi"]
    assert c["debut"] >= "2022-03-01" and c["fin"] <= "2023-03-01" and c["nb_versements"] in (12, 13)
    assert client.get("/simulation/rejeu", params={"positions": "CCCC.CI:100000", "debut": "2023-03-01", "fin": "2022-03-01"}).status_code == 422
    # horizon de 10 ans alors que l'historique est plus court : repli par la volatilité, annoncé, au lieu d'une erreur
    s = client.get("/simulation", params={"positions": "CCCC.CI:100000", "horizon": 2500})
    assert s.status_code == 200
    j = s.json()
    assert j["estimation"] == "volatilité" and j["lower"] < j["value_now"] < j["upper"] and any("trop court pour mesurer" in w for w in j["warnings"])
    jd = client.get("/simulation", params={"positions": "CCCC.CI:100000", "horizon": 60, "history_from": "2023-01-02"}).json()
    assert jd["history"][0]["date"] >= "2023-01-02"          # début d'historique choisi par date
    j1 = client.get("/simulation", params={"positions": "CCCC.CI:100000", "horizon": 60}).json()
    assert j1["estimation"] == "historique"


def test_market_cours_veille_bas_haut(client, db):
    """/market expose la veille (clôture précédente du titre), le bas et le haut de la dernière séance ; la veille est ajustée d'un fractionnement."""
    from datetime import date as d, timedelta

    from app.models import CorporateAction, Instrument, MarketPrice
    base = d(2026, 1, 5)
    ins = Instrument(ticker="SPLT.CI", code="SPLT", instrument_type="action", name="Split")
    ins2 = Instrument(ticker="PLAT.CI", code="PLAT", instrument_type="action", name="Plat")
    db.add_all([ins, ins2]); db.flush()
    for k in range(40):
        j = base + timedelta(days=k)
        # SPLT : cours 1000 puis 100 après fractionnement 10 pour 1 à la dernière séance ; PLAT : bas/haut absents sur la dernière séance
        db.add(MarketPrice(instrument_id=ins.id, session_date=j, open=1000 + k, high=1010 + k, low=990 + k, close=1000 + k if k < 39 else 100, volume=10,
                           source="t") if k < 39 else MarketPrice(instrument_id=ins.id, session_date=j, open=101, high=105, low=98, close=100, volume=10, source="t"))
        db.add(MarketPrice(instrument_id=ins2.id, session_date=j, open=None, high=None, low=None, close=500 + k, volume=5, source="t"))
    db.add(CorporateAction(instrument_id=ins.id, action_date=base + timedelta(days=39), kind="split", ratio=10.0, source="t"))
    db.commit()
    by = {r["ticker"]: r for r in client.get("/market").json()}
    s, p = by["SPLT.CI"], by["PLAT.CI"]
    assert s["last_close"] == pytest.approx(100) and s["previous_close"] == pytest.approx((1000 + 38) / 10)      # veille ramenée à l'échelle de la séance
    assert s["previous_date"] == (base + timedelta(days=38)).isoformat()
    assert s["open"] == pytest.approx(101) and s["low"] == pytest.approx(98) and s["high"] == pytest.approx(105)
    assert p["previous_close"] == pytest.approx(500 + 38) and p["open"] is None and p["low"] is None and p["high"] is None
