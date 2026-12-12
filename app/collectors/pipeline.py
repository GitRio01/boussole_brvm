"""Orchestration de la collecte quotidienne : chaque étape est isolée et journalisée (table journal_collecte)."""
from __future__ import annotations

import logging
from typing import Callable

from sqlalchemy.orm import Session

from app.collectors import brvm_docs, rss, sika_financials, sika_site
from app.collectors.http import Fetcher
from app.collectors.prices import collect_prices
from app.config import settings
from app.models import CollectionRun, Dividend, utcnow
from app.pipeline.loaders import upsert_articles, upsert_financials
from scripts.download_sika_history import make_session

log = logging.getLogger(__name__)
STEPS = ["prices", "news", "rss", "communiques", "docs", "bceao", "link", "macro", "dividends", "bonds"]


def step_prices(db: Session, ctx: dict) -> tuple[int, str]:
    b = collect_prices(db, make_session(), dry_run=ctx["dry_run"])
    msg = f"{b['titres']} titres mis à jour"
    if b["a_rebaser"]:
        msg += f" | BASE MODIFIÉE (re-télécharger l'historique complet) : {', '.join(b['a_rebaser'])}"
    if b["sans_donnees"]:
        msg += f" | sans données : {', '.join(b['sans_donnees'])}"
    if b["echecs"]:
        msg += f" | ÉCHEC base (connexion coupée, relancer) : {', '.join(b['echecs'])}"
    return b["ajoutes"], msg


def step_news(db: Session, ctx: dict) -> tuple[int, str]:
    items = sika_site.parse_news_list(ctx["fetcher"].get(sika_site.URL_NEWS).text)
    if not items:
        raise RuntimeError("aucun article reconnu : structure de la page Sika modifiée ?")
    return (0 if ctx["dry_run"] else upsert_articles(db, items)), f"{len(items)} articles lus"


def step_rss(db: Session, ctx: dict) -> tuple[int, str]:
    """Flux RSS ; --rss-pages N remonte dans l'archive (WordPress : ?paged=N) pour rattraper l'historique."""
    total, errors = 0, []
    for url in settings.rss_feed_list:
        try:
            for page in range(1, ctx["rss_pages"] + 1):
                items = rss.fetch_feed(ctx["fetcher"], url if page == 1 else f"{url}?paged={page}")
                if not items:
                    break
                total += 0 if ctx["dry_run"] else upsert_articles(db, items)
        except Exception as err:  # noqa: BLE001 - un flux en panne ne bloque pas les autres
            errors.append(f"{url.rsplit('/', 1)[-1] or url}: {err}")
    if errors and total == 0:
        raise RuntimeError("; ".join(errors))
    return total, ("flux en échec : " + "; ".join(errors)) if errors else f"{len(settings.rss_feed_list)} flux"


def step_communiques(db: Session, ctx: dict) -> tuple[int, str]:
    """Sika interdit le téléchargement de /docs/ (robots.txt) : on garde titre, société, date et lien, sans le PDF."""
    items = sika_site.parse_communiques(ctx["fetcher"].get(sika_site.URL_COMMUNIQUES).text)
    if not items:
        raise RuntimeError("aucun communiqué reconnu : structure de la page Sika modifiée ?")
    n = 0 if ctx["dry_run"] else brvm_docs.store_listed_documents(db, ctx["fetcher"], items, download=False)
    return n, f"{len(items)} communiqués listés (références seules : robots.txt de Sika interdit /docs/)"


def _collect_sources(db: Session, ctx: dict, sources: dict, source: str | None, label: str) -> tuple[int, str]:
    total, errors = 0, []
    kw = {"source": source} if source else {}
    for doc_type, url in sources.items():
        if ctx["dry_run"]:
            continue
        try:
            total += brvm_docs.collect_documents(db, ctx["fetcher"], doc_type, url, pages=ctx["doc_pages"],
                                                  max_new=ctx["doc_max_new"], errors=errors, **kw)
        except Exception as err:  # noqa: BLE001
            db.rollback()
            errors.append(f"{doc_type}: {str(err)[:150]}")
    if errors and total == 0 and len(errors) >= len(sources):
        raise RuntimeError(f"{label} injoignable : " + "; ".join(errors))
    return total, ("sources en échec : " + "; ".join(errors)) if errors else f"{len(sources)} sources"


def step_docs(db: Session, ctx: dict) -> tuple[int, str]:
    return _collect_sources(db, ctx, brvm_docs.SOURCES, None, "brvm.org")


def step_bceao(db: Session, ctx: dict) -> tuple[int, str]:
    """Documents BCEAO (taux directeurs, adjudications, interbancaire...) : PDF + texte (OCR si scan)."""
    return _collect_sources(db, ctx, brvm_docs.BCEAO_SOURCES, "bceao", "bceao.int")


def step_link(db: Session, ctx: dict) -> tuple[int, str]:
    """Rattache aux titres cotés les articles et documents pas encore liés (dictionnaire : app/nlp/companies.py)."""
    from app.pipeline.linking import link_all

    if ctx["dry_run"]:
        return 0, "simulation : aucune liaison écrite"
    st = link_all(db, only_new=True)
    return st["mentions"], (f"{st['articles']} articles et {st['documents']} documents examinés, "
                            f"{st['articles_lies']} + {st['documents_lies']} rattachés à un titre")


def step_macro(db: Session, ctx: dict) -> tuple[int, str]:
    """Transforme le texte des PDF BCEAO déjà collectés en séries chiffrées (table observations_macro)."""
    from sqlalchemy import select

    from app.collectors import bceao_rates
    from app.models import Document
    from app.pipeline.loaders import upsert_macro

    from collections import Counter

    from datetime import datetime, timedelta

    limite = datetime.utcnow() - timedelta(days=365)
    total, read, skipped, anciens = 0, 0, 0, 0
    reasons: Counter = Counter()
    samples: dict[str, str] = {}
    docs = db.execute(select(Document.id, Document.url, Document.published_at).where(Document.source == "bceao", Document.text.is_not(None))
                      .order_by(Document.id)).all()
    db.commit()
    for doc_id, url, publie in docs:
        vieux = publie is not None and publie < limite
        text = db.scalar(select(Document.text).where(Document.id == doc_id))
        try:
            kind, parsed = bceao_rates.parse_text(text or "")
        except Exception as err:  # noqa: BLE001 - un document illisible ne bloque pas les autres
            log.warning("macro : document ignoré %s : %s", url, err)
            if vieux:
                anciens += 1
                continue
            skipped += 1
            reasons["document illisible"] += 1
            samples.setdefault("document illisible", f"{url} :: {err}")
            continue
        if not kind:
            continue
        read += 1
        if vieux:       # PDF de plus d'un an : colonnes perdues à l'extraction, lignes volontairement non devinées ; sans effet sur le statut
            anciens += parsed.skipped
            if not ctx["dry_run"]:
                total += upsert_macro(db, parsed.rows, doc_url=url)
            continue
        skipped += parsed.skipped
        for reason, line in parsed.skip_details:
            reasons[reason] += 1
            samples.setdefault(reason, f"{url} :: {line}")
        if not ctx["dry_run"]:
            total += upsert_macro(db, parsed.rows, doc_url=url)
    msg = f"{read} documents chiffrés lus"
    if anciens:
        msg += f" | {anciens} lignes illisibles dans des documents de plus d'un an (non devinées)"
    if skipped:
        msg += f" | {skipped} lignes ignorées (format inattendu)"
        for reason, n_r in reasons.most_common():
            log.warning("macro : %d lignes ignorées - %s ; exemple : %s", n_r, reason, samples[reason])
        msg += " [" + ", ".join(f"{r}: {c}" for r, c in reasons.most_common()) + "]"
    return total, msg


def step_dividends(db: Session, ctx: dict) -> tuple[int, str]:
    from sqlalchemy import select

    items = sika_site.parse_dividends(ctx["fetcher"].get(sika_site.URL_DIVIDENDS).text)
    if not items:
        raise RuntimeError("aucun dividende reconnu : structure de la page Sika modifiée ?")
    n = 0
    if not ctx["dry_run"]:
        known = {d.key: d for d in db.scalars(select(Dividend))}
        for it in items:
            old = known.get(it["key"])
            if old is None:
                db.add(Dividend(**it))
                n += 1
            elif (old.amount, old.yield_pct) != (it["amount"], it["yield_pct"]):  # montant révisé
                old.amount, old.yield_pct = it["amount"], it["yield_pct"]
        db.commit()
    return n, f"{len(items)} lignes lues"


def step_financials(db: Session, ctx: dict) -> tuple[int, str]:
    """Chiffre d'affaires, résultat net, BNPA, dividende de chaque action (fiche société Sika). Données annuelles :
    étape à lancer à la demande ou chaque semaine, pas chaque jour (hors de STEPS)."""
    from sqlalchemy import select

    from app.collectors.prices import sika_ticker_for
    from app.models import Instrument

    done, empty, failed = 0, [], []
    for inst in db.scalars(select(Instrument).where(Instrument.instrument_type == "action").order_by(Instrument.ticker)):
        sika_t = sika_ticker_for(inst.ticker)
        if not sika_t:
            continue
        try:
            html = ctx["fetcher"].get(sika_financials.company_url(sika_t)).text
        except Exception as err:  # noqa: BLE001 - un titre en échec ne bloque pas les autres
            failed.append(f"{inst.ticker}: {str(err)[:60]}")
            continue
        rows = sika_financials.parse_financials(html)
        if not rows:
            empty.append(inst.ticker)
            continue
        if not ctx["dry_run"]:
            upsert_financials(db, inst.ticker, rows)
        done += 1
    if done == 0:
        raise RuntimeError("aucun tableau financier reconnu : structure de la page Sika modifiée ? "
                           + (f"échecs : {failed[:3]}" if failed else ""))
    msg = f"{done} sociétés lues"
    if empty:
        msg += f" | sans tableau : {', '.join(empty)}"
    if failed:
        msg += f" | échec : {', '.join(failed[:5])}"
    return done, msg


def step_etats_financiers(db: Session, ctx: dict) -> tuple[int, str]:
    """États financiers PDF (brvm.org) : télécharge les nouveaux puis relit tous les états (bilan résumé, ROE, endettement).
    Premier chargement : --doc-pages 120 --doc-max-new 2000 (la liste compte ~118 pages). Données annuelles : hors de STEPS."""
    from app.pipeline import balance_sheets

    added, errors = 0, []
    if not ctx["dry_run"]:
        added = brvm_docs.collect_financial_statements(db, ctx["fetcher"], pages=ctx["doc_pages"], max_new=ctx["doc_max_new"], errors=errors)
    rep = balance_sheets.run(db, dry_run=ctx["dry_run"])
    msg = f"{added} PDF ajoutés | {rep['n_docs']} états lus -> {rep['n_rows']} exercices ({rep['changed']} modifiés)"
    if rep["skipped"]:
        msg += " | non exploités : " + ", ".join(f"{k} ({v})" for k, v in rep["skipped"].most_common())
    if rep["ocr_pending"]:
        msg += f" | {rep['ocr_pending']} PDF scannés sans OCR"
    if errors:
        msg += " | sources en échec : " + "; ".join(errors)
    return added, msg


def step_bonds(db: Session, ctx: dict) -> tuple[int, str]:
    """Cotations du jour des obligations (brvm.org). Pas d'historique : une journée manquée ne se rattrape pas, d'où l'étape quotidienne."""
    from app.collectors import bonds as bc
    from app.pipeline import bonds as pipe

    rows: list[dict] = []
    for cat, url in bc.LISTINGS.items():
        rows += bc.parse_listing_html(ctx["fetcher"].get(url).text, cat)
    uniq: dict[str, dict] = {}
    for r in rows:                      # une obligation peut figurer dans deux listes : la première catégorie gagne
        uniq.setdefault(r["code"], r)
    rows = list(uniq.values())
    if not rows:
        raise RuntimeError("aucune obligation reconnue : structure de la page BRVM modifiée ?")
    if ctx["dry_run"]:
        return 0, f"{len(rows)} obligations lues (rien écrit)"
    res = pipe.upsert_bonds(db, rows)
    return res.get("quotes", 0), f"{len(rows)} obligations lues | {res}"


RUNNERS: dict[str, Callable[[Session, dict], tuple[int, str]]] = {
    "prices": step_prices, "news": step_news, "rss": step_rss, "communiques": step_communiques,
    "docs": step_docs, "bceao": step_bceao, "link": step_link, "macro": step_macro, "dividends": step_dividends,
    "financials": step_financials, "etats_financiers": step_etats_financiers, "bonds": step_bonds,
}


def run_steps(db: Session, steps: list[str], dry_run: bool = False, doc_pages: int = 1,
              doc_max_new: int | None = 50, fetcher=None, rss_pages: int = 1) -> list[dict]:
    """Exécute les étapes demandées ; une étape en échec n'empêche pas les suivantes."""
    ctx = {"dry_run": dry_run, "fetcher": fetcher or Fetcher(), "doc_pages": doc_pages, "doc_max_new": doc_max_new, "rss_pages": rss_pages}
    results = []
    for step in steps:
        run = CollectionRun(step=step)
        if not dry_run:
            db.add(run)
            db.commit()
        try:
            n, msg = RUNNERS[step](db, ctx)
            status = "partiel" if ("échec" in msg or "BASE MODIFIÉE" in msg or "ignorées" in msg or "ÉCHEC base" in msg) else "ok"
        except Exception as err:  # noqa: BLE001
            db.rollback()
            n, msg, status = 0, str(err)[:2000], "erreur"
            log.error("Étape %s : %s", step, err)
        results.append({"step": step, "status": status, "n": n, "message": msg})
        if not dry_run:
            run.status, run.n_items, run.message, run.finished_at = status, n, msg, utcnow()
            db.merge(run)
            db.commit()
    return results
