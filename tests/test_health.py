from contextlib import contextmanager
from datetime import date, datetime

from app.models import CollectionRun, Instrument, MarketPrice
from app.pipeline.health import collection_health, missing_sessions


def test_calendar_flags_missing_weekday_and_ignores_weekend(db):
    inst = Instrument(ticker="SNTS.SN", code="SNTS", country="SN")
    db.add(inst)
    db.flush()
    for d in (date(2026, 11, 23), date(2026, 11, 25)):          # lundi et mercredi ; pas de mardi 24
        db.add(MarketPrice(instrument_id=inst.id, session_date=d, close=100.0, volume=1))
    db.add(CollectionRun(step="prices", started_at=datetime(2026, 11, 23, 19, 0), status="ok", n_items=56))
    db.commit()

    @contextmanager
    def factory():
        yield db

    h = collection_health(factory, today=date(2026, 11, 26), days=5)
    cal = h["calendrier"]
    assert all(d.weekday() < 5 for d in cal["jour"])
    assert date(2026, 11, 24) in missing_sessions(cal, today=date(2026, 11, 26))
    assert h["dernier_cours"] == date(2026, 11, 25)
    assert h["dernieres_executions"].iloc[0]["etape"] == "prices"
