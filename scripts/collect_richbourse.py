"""Collecte incrémentale Richbourse (BLOQUÉE par le site : 403 ; conservée pour mémoire) : nouveaux cours + fractionnements.

    python -m scripts.collect_richbourse --tickers SNTS.SN SGBC.CI      # titres précis
    python -m scripts.collect_richbourse --all --dry-run                # tous les titres en base, sans écrire
    python -m scripts.collect_richbourse --tickers SNTS.SN --save-html data/html_debug

Si un titre ne rend rien (structure de page modifiée), relancer avec --save-html : le HTML brut
reçu est conservé pour diagnostic. Aucun contournement de protection : robots.txt est respecté.
"""
import argparse
import logging
from datetime import timedelta

import pandas as pd
from sqlalchemy import func, select

from app.config import setup_logging
from app.database import SessionLocal
from app.models import Instrument, MarketPrice
from app.pipeline.loaders import upsert_corporate_actions, upsert_prices
from app.pipeline.validation import clean_prices
from app.scrapers.richbourse import RichbourseScraper

log = logging.getLogger("collect_richbourse")
OVERLAP_DAYS = 10  # recouvrement : sert de base au calcul de la variation et rattrape les corrections


def collect_one(db, scraper: RichbourseScraper, ticker: str, dry_run: bool) -> tuple[int, int]:
    """Retourne (cours écrits, fractionnements trouvés) pour un titre."""
    inst = db.scalar(select(Instrument).where(Instrument.ticker == ticker))
    last = None
    if inst:
        last = db.scalar(select(func.max(MarketPrice.session_date)).where(MarketPrice.instrument_id == inst.id))
    start = pd.Timestamp(last - timedelta(days=OVERLAP_DAYS)).date() if last else None

    splits = scraper.fetch_splits(ticker)
    prices = scraper.fetch_prices(ticker, start=start)
    if prices.empty:
        return 0, len(splits)
    prices["ticker"] = ticker
    clean, report = clean_prices(prices)
    log.info("%s : %s", ticker, report.summary())
    n_written = 0
    if not dry_run:
        upsert_corporate_actions(db, ticker, splits, "richbourse")
        n_written = upsert_prices(db, clean, "richbourse", reference_rows=1 if last else 0)
    else:
        n_written = max(len(clean) - (1 if last else 0), 0)
    return n_written, len(splits)


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--tickers", nargs="+", help="ex. SNTS.SN SGBC.CI")
    g.add_argument("--all", action="store_true", help="toutes les actions présentes en base")
    p.add_argument("--dry-run", action="store_true", help="n'écrit rien en base")
    p.add_argument("--save-html", default=None, help="dossier où conserver le HTML brut (diagnostic)")
    a = p.parse_args()

    scraper = RichbourseScraper(save_html_dir=a.save_html)
    with SessionLocal() as db:
        tickers = ([t.upper() for t in a.tickers] if a.tickers else
                   list(db.scalars(select(Instrument.ticker).where(Instrument.instrument_type == "action")
                                   .order_by(Instrument.ticker))))
        total, failures = 0, []
        for t in tickers:
            try:
                n, s = collect_one(db, scraper, t, a.dry_run)
                total += n
                print(f"{t:10s} +{n} cours | {s} fractionnement(s) connu(s)")
            except Exception as err:  # noqa: BLE001 - un titre en échec ne doit pas bloquer les autres
                db.rollback()
                failures.append(t)
                log.error("%s : échec (%s)", t, err)
    print(f"\nTotal : {total} cours{' (simulation)' if a.dry_run else ' écrits'} ; échecs : {failures or 'aucun'}")


if __name__ == "__main__":
    main()
