"""Exporte les indicateurs techniques de tous les titres (CSV) pour inspection ou notebooks.

    python -m scripts.build_features --output data/features.csv
"""
import argparse

import pandas as pd
from sqlalchemy import select

from app.config import setup_logging
from app.database import SessionLocal
from app.features.technical import add_technical_indicators
from app.models import Instrument, MarketPrice


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--output", default="data/features.csv")
    a = p.parse_args()
    with SessionLocal() as db:
        rows = db.execute(select(Instrument.ticker, MarketPrice.session_date, MarketPrice.open, MarketPrice.high,
                                 MarketPrice.low, MarketPrice.close, MarketPrice.volume)
                          .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)).all()
    frame = pd.DataFrame(rows, columns=["ticker", "session_date", "open", "high", "low", "close", "volume"])
    out = add_technical_indicators(frame)
    out.to_csv(a.output, index=False)
    print(f"{len(out)} lignes, {out.ticker.nunique()} titres -> {a.output}")


if __name__ == "__main__":
    main()
