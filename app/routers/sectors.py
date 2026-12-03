"""Marché par secteur : performances, volatilité, valorisation et liquidité, avec le détail des titres."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CorporateAction, Instrument, MarketPrice
from app.nlp.names import full_name
from app.nlp.sectors import SECTORS, sector_of
from app.pipeline.adjust import adjust_for_splits
from app.routers.fundamentals import fundamentals_overview
from app.schemas import SectorOut, SectorsOut, SectorTitle

router = APIRouter(tags=["Marché"])
NOTE = ("Les performances sectorielles sont des moyennes simples des titres du secteur (non pondérées par la capitalisation) ; "
        "PER, rendement, ROE et marge nette sont des médianes. Sur les longues périodes, seuls les titres cotés depuis assez longtemps sont comptés. Les secteurs suivent les sept indices sectoriels de la BRVM.")


# Périodes proposées (clé, jours calendaires) ; « ytd » = depuis le 1er janvier.
PERIOD_DAYS = {"1d": 1, "1w": 7, "2w": 14, "1m": 30, "3m": 91, "6m": 182, "1y": 365, "2y": 730, "3y": 1095,
               "5y": 1826, "7y": 2557, "10y": 3652}


def _perfs(g: pd.DataFrame) -> dict[str, float | None]:
    out = {k: _perf(g, d) for k, d in PERIOD_DAYS.items()}
    out["ytd"] = _perf_ytd(g)
    return out


def _perf(g: pd.DataFrame, days: int) -> float | None:
    """Variation du dernier cours par rapport au dernier cours connu `days` jours calendaires plus tôt."""
    last = g["session_date"].iloc[-1]
    ref = g[g["session_date"] <= last - pd.Timedelta(days=days)]
    if ref.empty:
        return None
    return float(g["close"].iloc[-1] / ref["close"].iloc[-1] - 1) * 100


def _perf_ytd(g: pd.DataFrame) -> float | None:
    last = g["session_date"].iloc[-1]
    ref = g[g["session_date"] < pd.Timestamp(year=last.year, month=1, day=1)]
    return None if ref.empty else float(g["close"].iloc[-1] / ref["close"].iloc[-1] - 1) * 100


def _vol60(closes: np.ndarray) -> float | None:
    r = np.diff(np.log(closes[closes > 0]))[-60:]
    return float(np.std(r, ddof=1) * 100) if len(r) >= 30 else None


def _mean(xs):
    xs = [x for x in xs if x is not None and not pd.isna(x)]
    return float(np.mean(xs)) if xs else None


def _median(xs):
    xs = [x for x in xs if x is not None and not pd.isna(x)]
    return float(np.median(xs)) if xs else None


_CACHE: dict = {}          # (dernière séance) -> (horodatage, réponse) : le calcul relit dix ans de cours de tous les titres
TTL_S = 900


@router.get("/sectors", response_model=SectorsOut)
def sectors(db: Session = Depends(get_db)):
    import time
    last_day = db.scalar(select(func.max(MarketPrice.session_date)))
    if last_day is None:
        return SectorsOut(as_of=None, reference={}, sectors=[], note=NOTE)
    cle = (last_day, db.scalar(select(func.max(MarketPrice.id))), db.scalar(select(func.count(MarketPrice.id))))
    hit = _CACHE.get(cle)
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    res = _calcul_secteurs(db, last_day)
    _CACHE.clear()
    _CACHE[cle] = (time.time(), res)
    return res


def _calcul_secteurs(db: Session, last_day):
    since = last_day - timedelta(days=3700)
    rows = db.execute(select(Instrument.ticker, Instrument.code, Instrument.name, Instrument.id, Instrument.instrument_type,
                             MarketPrice.session_date, MarketPrice.close, MarketPrice.volume, MarketPrice.variation)
                      .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)
                      .where(MarketPrice.session_date >= since).order_by(Instrument.ticker, MarketPrice.session_date)).all()
    frame = pd.DataFrame(rows, columns=["ticker", "code", "name", "iid", "type", "session_date", "close", "volume", "variation"])
    frame["session_date"] = pd.to_datetime(frame["session_date"])
    actions: dict[int, list] = {}
    for a in db.scalars(select(CorporateAction).where(CorporateAction.kind == "split")):
        actions.setdefault(a.instrument_id, []).append((a.action_date, a.ratio))
    funds = {f.ticker: f for f in fundamentals_overview(db)}

    per_sector: dict[str, list[dict]] = {s: [] for s in SECTORS}
    reference: dict[str, float | None] = {}
    for ticker, g in frame.groupby("ticker"):
        g = adjust_for_splits(g.reset_index(drop=True), actions.get(int(g["iid"].iloc[0]), []))
        g = g[g["close"] > 0].reset_index(drop=True)
        if len(g) < 5:
            continue
        code, kind = str(g["code"].iloc[0]), str(g["type"].iloc[0])
        perfs = _perfs(g)
        stats = {k: perfs[k] for k in ("1m", "3m", "1y", "ytd")}
        if ticker == "BRVMC":
            reference = {f"perf_{k}": v for k, v in perfs.items()}
        sec = sector_of(code)
        if kind != "action" or sec is None:
            continue
        last20 = g.tail(20)
        var = g["variation"].iloc[-1]
        f = funds.get(ticker)
        per_sector[sec].append(dict(
            ticker=ticker, name=full_name(code, g["name"].iloc[0]), last_close=float(g["close"].iloc[-1]),
            variation=None if pd.isna(var) else float(var), perf_1m=stats["1m"], perf_3m=stats["3m"], perf_ytd=stats["ytd"],
            perf_1y=stats["1y"], perfs=perfs, vol_60=_vol60(g["close"].to_numpy(dtype=float)),
            per=f.per if f and f.per and f.per > 0 else None, dividend_yield=f.dividend_yield if f else None,
            roe=f.roe if f else None, net_margin=f.net_margin if f else None,
            turnover=float((last20["close"] * last20["volume"].fillna(0)).sum() / 1e6)))

    out: list[SectorOut] = []
    for name in SECTORS:
        ts = per_sector[name]
        if not ts:
            continue
        ranked = sorted((t for t in ts if t["perf_1m"] is not None), key=lambda t: t["perf_1m"])
        vs = [t["variation"] for t in ts]
        out.append(SectorOut(
            name=name, n_titles=len(ts), n_up=sum(1 for v in vs if v is not None and v > 0), n_down=sum(1 for v in vs if v is not None and v < 0),
            n_flat=sum(1 for v in vs if v == 0), variation=_mean(vs), perf_1m=_mean(t["perf_1m"] for t in ts),
            perf_3m=_mean(t["perf_3m"] for t in ts), perf_ytd=_mean(t["perf_ytd"] for t in ts), perf_1y=_mean(t["perf_1y"] for t in ts),
            perfs={k: _mean(t["perfs"][k] for t in ts) for k in ts[0]["perfs"]},
            vol_60=_median(t["vol_60"] for t in ts), per=_median(t["per"] for t in ts), dividend_yield=_median(t["dividend_yield"] for t in ts),
            roe=_median(t["roe"] for t in ts), net_margin=_median(t["net_margin"] for t in ts),
            turnover_20=sum(t["turnover"] for t in ts), best=ranked[-1]["ticker"] if ranked else None, worst=ranked[0]["ticker"] if ranked else None,
            titles=[SectorTitle(**{k: t[k] for k in SectorTitle.model_fields}) for t in sorted(ts, key=lambda t: -(t["perf_1m"] if t["perf_1m"] is not None else -1e9))]))
    return SectorsOut(as_of=pd.Timestamp(last_day).date(), reference=reference, sectors=out, note=NOTE)
