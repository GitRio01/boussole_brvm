from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml.scenario import scenario_from_history
from app.models import CorporateAction, Document, Instrument
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from tests.conftest import synthetic_prices


@pytest.fixture()
def client(db):
    return TestClient(app)


def _seed(db, n=600):
    clean, _ = clean_prices(pd.concat([synthetic_prices(n, "SNTS.SN", seed=1), synthetic_prices(n, "BRVMC", seed=2)]))
    upsert_prices(db, clean, "test")


def test_scenario_interval_and_coverage():
    h = synthetic_prices(800, "X", seed=3)
    r = scenario_from_history(h, 20)
    assert r["lower_90"] < r["predicted_close"] == r["last_close"] < r["upper_90"]
    assert r["interval_coverage"] is not None and 0.5 < r["interval_coverage"] <= 1.0
    wide = scenario_from_history(h, 20, widen=1.2)
    assert wide["upper_90"] - wide["lower_90"] == pytest.approx(1.2 * (r["upper_90"] - r["lower_90"]), rel=0.05)
    # plus l'horizon est long, plus l'intervalle est large
    assert scenario_from_history(h, 60)["upper_90"] - scenario_from_history(h, 60)["lower_90"] > r["upper_90"] - r["lower_90"]


def test_scenario_too_short_history_raises():
    with pytest.raises(ValueError):
        scenario_from_history(synthetic_prices(80, "X"), 60)


def test_scenario_endpoint_and_widening(client, db):
    _seed(db)
    base = client.get("/scenario/snts.sn", params={"horizon": 20}).json()
    assert base["horizon"] == 20 and base["interval_widened"] is False and base["n_samples"] > 100
    last = pd.Timestamp(base["last_date"]).to_pydatetime()
    db.add(Document(source="brvm", doc_type="avis", url="s1", title="Avis", ticker="SNTS.SN", published_at=last))
    db.commit()
    j = client.get("/scenario/SNTS.SN", params={"horizon": 20}).json()
    assert j["interval_widened"] is True and j["predicted_close"] == base["predicted_close"]
    assert client.get("/scenario/SNTS.SN", params={"horizon": 500}).status_code == 422
    assert client.get("/scenario/INCONNU").status_code == 404


def test_scenario_short_history_is_422(client, db):
    clean, _ = clean_prices(synthetic_prices(90, "NEW.SN", seed=5))
    upsert_prices(db, clean, "test")
    assert client.get("/scenario/NEW.SN", params={"horizon": 60}).status_code == 422


def test_market_rows_sorted_and_flag_recent_documents(client, db):
    _seed(db)
    rows = client.get("/market").json()
    assert {r["ticker"] for r in rows} == {"SNTS.SN", "BRVMC"} and all(r["recent_documents"] == 0 for r in rows)
    ranges = [r["range_5_adjusted"] for r in rows]
    assert ranges == sorted(ranges, reverse=True) and all(v > 0 for v in ranges)
    last = datetime.fromisoformat(rows[0]["last_date"])
    db.add(Document(source="brvm", doc_type="convocations_ag", url="m1", title="AG", ticker="SNTS.SN", published_at=last))
    db.add(Document(source="bceao", doc_type="bceao_x", url="m2", title="taux", ticker="BRVMC", published_at=last))
    db.commit()
    by = {r["ticker"]: r for r in client.get("/market").json()}
    assert by["SNTS.SN"]["interval_widened"] is True and by["BRVMC"]["interval_widened"] is False
    assert by["SNTS.SN"]["range_5_adjusted"] == pytest.approx(1.2 * by["SNTS.SN"]["range_5"])


def test_events_kinds(client, db):
    _seed(db)
    now = datetime.now()
    inst = db.query(Instrument).filter_by(ticker="SNTS.SN").one()
    db.add_all([
        Document(source="brvm", doc_type="convocations_ag", url="e1", title="Convocation AG", ticker="SNTS.SN", published_at=now - timedelta(days=10)),
        Document(source="brvm", doc_type="avis", url="e2", title="Avis de mise en paiement du dividende", ticker="SNTS.SN", published_at=now - timedelta(days=20)),
        Document(source="brvm", doc_type="notations", url="e3", title="Notation", ticker="SNTS.SN", published_at=now - timedelta(days=30)),
        Document(source="bceao", doc_type="bceao_taux", url="e4", title="taux", ticker="SNTS.SN", published_at=now - timedelta(days=5)),
        CorporateAction(instrument_id=inst.id, action_date=(now - timedelta(days=40)).date(), kind="split", ratio=10.0),
    ])
    db.commit()
    ev = client.get("/events/SNTS.SN", params={"days": 100}).json()
    assert [e["kind"] for e in ev] == ["split", "document", "dividende", "ag"]   # ordre chronologique, sans le document BCEAO
    assert client.get("/events/INCONNU").status_code == 404


def test_full_names_cover_listed_codes_and_prefer_stored_name():
    from app.nlp.companies import COMPANIES
    from app.nlp.names import FULL_NAMES, full_name
    assert set(COMPANIES) <= set(FULL_NAMES)
    assert full_name("SCRC") == "Sucrivoire Côte d'Ivoire" and full_name("SCRC", "Nom en base") == "Nom en base"
    assert full_name("XXXX") is None and full_name(None) is None
