"""Télécharge dans data/raw/pdf les PDF d'états financiers à lire à la main (plan_lecture.json, établi à partir de echecs_etats.jsonl).

    python -m scripts.fetch_statement_pdfs --limit 30            # les 30 premiers du plan (les plus récents d'abord)
    python -m scripts.fetch_statement_pdfs --offset 30 --limit 30

Les fichiers déjà présents sont ignorés. Nom : RANG_TICKER_ANNEES.pdf (ex. 004_BOAB.BJ_2024-2025.pdf). Aucune écriture en base.
"""
import argparse
import json
import logging
from pathlib import Path

from app.collectors.http import Fetcher
from app.config import setup_logging

log = logging.getLogger("fetch_statement_pdfs")


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plan", default="../data/raw/plan_lecture.json")
    p.add_argument("--out", default="../data/raw/pdf")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=30)
    a = p.parse_args()
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))[a.offset:a.offset + a.limit]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    fetcher, ok, fail = Fetcher(), 0, 0
    for r in plan:
        name = f"{r['rang']:03d}_{r['ticker']}_{'-'.join(str(y) for y in r['covers'])}.pdf"
        dest = out / name
        if dest.exists() and dest.stat().st_size > 1000:
            ok += 1
            continue
        try:
            dest.write_bytes(fetcher.get(r["url"]).content)
            ok += 1
            print(f"  {name} ({dest.stat().st_size / 1e6:.1f} Mo)  #{r['id']}")
        except Exception as err:  # noqa: BLE001
            fail += 1
            print(f"  ÉCHEC {name} : {err}")
    print(f"Terminé : {ok} présents, {fail} en échec -> {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
