"""Tests de la collecte quotidienne : parseurs validés sur de VRAIES pages Sika enregistrées,
flux RSS / listes BRVM / PDF sur données synthétiques (structure réelle non encore observée)."""
import io
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.collectors import brvm_docs, pipeline, rss, sika_site
from app.models import CollectionRun, Dividend, Document, NewsArticle

FIX = Path(__file__).parent / "fixtures"
read = lambda n: (FIX / n).read_text(encoding="utf-8")  # noqa: E731


# ---------- Sika (pages réelles) ----------
def test_sika_news_real_page():
    items = sika_site.parse_news_list(read("sika_actualites.html"))
    assert len(items) >= 5
    assert all(i["url"].startswith("https://") and i["title"] and i["published_at"] for i in items)
    assert len({i["url"] for i in items}) == len(items)


def test_sika_communiques_real_page():
    items = sika_site.parse_communiques(read("sika_communiques.html"))
    assert len(items) >= 20
    assert all(i["url"].lower().endswith(".pdf") and i["company"] for i in items)


def test_sika_dividends_real_page():
    items = sika_site.parse_dividends(read("sika_dividendes.html"))
    d = next(i for i in items if i["company"].startswith("AFRICA GLOBAL") and i["year"] == 2022)
    assert d["amount"] == 83 and d["yield_pct"] == pytest.approx(3.22)
    assert {i["year"] for i in items} == {2022, 2023, 2024, 2025}
    assert len({i["key"] for i in items}) == len(items)


# ---------- RSS ----------
RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>t</title>
<item><title>La BCEAO relève ses taux</title><link>https://x.test/a1</link>
<pubDate>Fri, 20 Nov 2026 10:00:00 +0000</pubDate><category>Finance</category>
<description>Résumé</description><content:encoded><![CDATA[<p>Texte <b>complet</b> de l'article.</p>]]></content:encoded></item>
<item><title>Sans lien</title></item></channel></rss>""".encode("utf-8")


def test_parse_feed_full_text_and_skip_invalid():
    items = rss.parse_feed(RSS, "financial_afrik")
    assert len(items) == 1
    a = items[0]
    assert a["content"] == "Texte complet de l'article." and a["section"] == "Finance"
    assert a["published_at"] == datetime(2026, 11, 20, 10, 0)


# ---------- Listes BRVM + PDF ----------
LIST = """<table><tr><td>15/11/2026</td><td>Avis n°123 dividende</td>
<td><a href="/sites/default/files/20261115_-_avis_ndeg123_brvmdg.pdf">Télécharger</a></td></tr>
<tr><td><a href="https://www.brvm.org/sites/default/files/boc_20261120.pdf">BOC</a></td></tr>
<tr><td><a href="/page.html">autre</a></td></tr></table>"""


def make_pdf(text: str) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    page = w.add_blank_page(200, 200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    st = DecodedStreamObject()
    st.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = w._add_object(st)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_parse_listing_pdf_links_and_dates():
    items = brvm_docs.parse_listing(LIST, "https://www.brvm.org/fr/avis")
    assert [i["url"].rsplit("/", 1)[-1] for i in items] == ["20261115_-_avis_ndeg123_brvmdg.pdf", "boc_20261120.pdf"]
    assert items[0]["published_at"] == datetime(2026, 11, 15) and items[1]["published_at"] == datetime(2026, 11, 20)


def test_extract_pdf_text_and_blank():
    assert "Dividende SNTS" in brvm_docs.extract_pdf_text(make_pdf("Dividende SNTS"))
    assert brvm_docs.extract_pdf_text(b"pas un pdf") == ""


class FakeResp:
    def __init__(self, content=b"", text=""):
        self.content, self.text = content, text


class FakeFetcher:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        for k, v in self.routes.items():
            if url.startswith(k) or url.endswith(k):
                return v
        raise RuntimeError("404 " + url)


def test_collect_documents_idempotent(db):
    pdf = make_pdf("Avis dividende")
    f = FakeFetcher({"https://www.brvm.org/fr/avis": FakeResp(text=LIST), ".pdf": FakeResp(content=pdf)})
    assert brvm_docs.collect_documents(db, f, "avis", "https://www.brvm.org/fr/avis") == 2
    n_calls = len(f.calls)
    assert brvm_docs.collect_documents(db, f, "avis", "https://www.brvm.org/fr/avis") == 0   # déjà connus
    assert len(f.calls) == n_calls + 1                                                       # liste seule, pas de PDF
    doc = db.scalars(select(Document)).first()
    assert "Avis dividende" in doc.text and not doc.needs_ocr and doc.doc_type == "avis"


def test_scanned_pdf_flagged_for_ocr(db):
    f = FakeFetcher({"https://www.brvm.org/fr/avis": FakeResp(text=LIST), ".pdf": FakeResp(content=make_pdf(""))})
    brvm_docs.collect_documents(db, f, "avis", "https://www.brvm.org/fr/avis")
    assert all(d.needs_ocr for d in db.scalars(select(Document)))


# ---------- Orchestration ----------
def test_pipeline_isolates_failures_and_logs(db, monkeypatch):
    f = FakeFetcher({sika_site.URL_NEWS: FakeResp(text=read("sika_actualites.html")),
                     sika_site.URL_DIVIDENDS: FakeResp(text=read("sika_dividendes.html")),
                     sika_site.URL_COMMUNIQUES: FakeResp(text="<html></html>")})   # page vide -> erreur isolée
    res = pipeline.run_steps(db, ["communiques", "news", "dividends"], fetcher=f)
    st = {r["step"]: r for r in res}
    assert st["communiques"]["status"] == "erreur" and st["news"]["status"] == "ok" and st["dividends"]["status"] == "ok"
    assert db.scalar(select(func.count()).select_from(NewsArticle)) == st["news"]["n"] > 0
    assert db.scalar(select(func.count()).select_from(Dividend)) == st["dividends"]["n"] > 0
    assert {r.status for r in db.scalars(select(CollectionRun))} == {"erreur", "ok"}
    # relance : rien de nouveau (idempotent)
    assert pipeline.run_steps(db, ["news", "dividends"], fetcher=f)[1]["n"] == 0


def test_dry_run_writes_nothing(db):
    f = FakeFetcher({sika_site.URL_NEWS: FakeResp(text=read("sika_actualites.html"))})
    pipeline.run_steps(db, ["news"], dry_run=True, fetcher=f)
    assert db.scalar(select(func.count()).select_from(NewsArticle)) == 0
    assert db.scalar(select(func.count()).select_from(CollectionRun)) == 0


# ---------- Cours quotidiens (API Sika simulée) ----------
def _sika_df(rows):
    import pandas as pd
    df = pd.DataFrame(rows, columns=["d", "Open", "High", "Low", "Close", "Volume"])
    df["date_parsed"] = pd.to_datetime(df.pop("d"))
    return df


def _seed(db):
    from app.models import Instrument, MarketPrice
    inst = Instrument(ticker="SNTS.SN", code="SNTS", country="SN", name="Sonatel")
    db.add(inst)
    db.flush()
    db.add(MarketPrice(instrument_id=inst.id, session_date=datetime(2026, 11, 18).date(), open=100, high=100,
                       low=100, close=100.0, volume=10, source="seed"))
    db.commit()
    return inst


def test_prices_incremental_and_rebase_guard(db, monkeypatch):
    from app.collectors import prices
    from app.models import MarketPrice
    _seed(db)
    ok = _sika_df([("2026-11-18", 100, 100, 100, 100, 10), ("2026-11-19", 100, 103, 99, 102, 50),
                   ("2026-11-20", 102, 104, 101, 103, 60)])
    monkeypatch.setattr(prices, "get_full_history", lambda *a, **k: ok)
    monkeypatch.setattr(prices, "sika_ticker_for", lambda t: "SNTS.sn")
    b = prices.collect_prices(db, None, today=datetime(2026, 11, 21).date())
    assert b["ajoutes"] == 2 and b["a_rebaser"] == []
    assert db.scalar(select(func.count()).select_from(MarketPrice)) == 3
    # même collecte relancée : rien de neuf
    assert prices.collect_prices(db, None, today=datetime(2026, 11, 21).date())["ajoutes"] == 0
    # Sika a re-basé la série (fractionnement) : on n'ajoute rien et on signale
    rebased = _sika_df([("2026-11-20", 51, 52, 50, 51.5, 120), ("2026-11-23", 52, 53, 51, 52, 80)])
    monkeypatch.setattr(prices, "get_full_history", lambda *a, **k: rebased)
    b = prices.collect_prices(db, None, today=datetime(2026, 11, 24).date())
    assert b["a_rebaser"] == ["SNTS.SN"] and b["ajoutes"] == 0


def test_prices_small_gap_is_rescaled_not_refused(db, monkeypatch):
    """Base fusionnée ajustée : un écart de ~4 % sur la séance commune (dividende) recale les nouveaux cours."""
    from app.collectors import prices
    from app.models import MarketPrice
    _seed(db)                                       # close 100 le 18/11 en base
    sika = _sika_df([("2026-11-18", 104, 104, 104, 104, 10), ("2026-11-19", 104, 107, 103, 106.08, 50)])
    monkeypatch.setattr(prices, "get_full_history", lambda *a, **k: sika)
    monkeypatch.setattr(prices, "sika_ticker_for", lambda t: "SNTS.sn")
    b = prices.collect_prices(db, None, today=datetime(2026, 11, 20).date())
    assert b["a_rebaser"] == [] and b["ajoutes"] == 1 and b["recales"] == ["SNTS.SN"]
    new = db.scalar(select(MarketPrice).where(MarketPrice.session_date == datetime(2026, 11, 19).date()))
    assert abs(new.close - 102.0) < 0.01             # 106.08 × (100 / 104)


def test_sika_relative_links_made_absolute():
    html = read("sika_communiques.html").replace("https://www.sikafinance.com/docs/", "/docs/")
    items = sika_site.parse_communiques(html)
    assert items and all(i["url"].startswith("https://www.sikafinance.com/docs/") for i in items)
    news = read("sika_actualites.html").replace("https://www.sikafinance.com/", "/")
    assert all(i["url"].startswith("https://www.sikafinance.com/") for i in sika_site.parse_news_list(news))


def test_communiques_stored_without_download(db):
    f = FakeFetcher({sika_site.URL_COMMUNIQUES: FakeResp(text=read("sika_communiques.html"))})
    r = pipeline.run_steps(db, ["communiques"], fetcher=f)[0]
    assert r["status"] == "ok" and r["n"] >= 20
    assert f.calls == [sika_site.URL_COMMUNIQUES]          # aucun PDF demandé
    assert all(d.text is None and not d.needs_ocr for d in db.scalars(select(Document)))


# ---------- OCR des PDF scannés ----------
def make_scanned_pdf(text: str) -> bytes:
    """PDF ne contenant qu'une IMAGE de texte (aucun texte natif), comme un document scanné."""
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1240, 400), "white")
    font = next((ImageFont.truetype(p, 48) for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",) if Path(p).exists()),
                ImageFont.load_default())
    ImageDraw.Draw(img).text((40, 150), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=620, height=200)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


def test_is_scanned_detection():
    from app.collectors import ocr
    assert ocr.is_scanned("", 1) and ocr.is_scanned("  \n ", 3) and not ocr.is_scanned("Texte natif assez long", 1)


def test_scanned_pdf_read_by_ocr(db):
    from app.collectors import ocr
    if not ocr.ocr_available():
        pytest.skip("Tesseract (fra) non installé")
    data = make_scanned_pdf("Dividende de 1500 FCFA par action")
    assert brvm_docs.extract_pdf_text(data) == ""             # pypdf ne voit rien : c'est bien un scan
    text, missing = brvm_docs.extract_text_or_ocr(data)
    assert not missing and "dividende" in text.lower() and "1500" in text.replace(" ", "")


def test_scanned_pdf_without_ocr_is_flagged(monkeypatch):
    from app.collectors import ocr
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    text, missing = brvm_docs.extract_text_or_ocr(make_pdf(""))
    assert text == "" and missing


# ---------- Agence Ecofin (page de rubrique enregistrée : VRAIE page) ----------
def test_ecofin_section_page_real():
    from datetime import date
    from app.collectors import ecofin_html
    items = ecofin_html.parse_section_page(read("ecofin_finance.html"), today=date(2026, 11, 22))
    assert len(items) == 30 and len({i["url"] for i in items}) == 30
    brvm = next(i for i in items if "coris-bank-ci" in i["url"])
    assert brvm["title"].startswith("BRVM") and brvm["published_at"] == datetime(2026, 11, 20)
    assert brvm["section"] == "Actualités Finance" and brvm["url"].startswith("https://www.agenceecofin.com/")
    assert sum(1 for i in items if i["content"]) >= 25


def test_ecofin_date_year_rollover():
    from datetime import date
    from app.collectors import ecofin_html
    assert ecofin_html.date_from_url("/a/3112-1-x", today=date(2027, 1, 2)) == datetime(2026, 12, 31)


def test_ecofin_import_idempotent(db):
    from datetime import date
    from app.collectors import ecofin_html
    from app.pipeline.loaders import upsert_articles
    items = ecofin_html.parse_section_page(read("ecofin_finance.html"), today=date(2026, 11, 22))
    assert upsert_articles(db, items) == 30
    assert upsert_articles(db, items) == 0
    assert ecofin_html.parse_section_page("<html>rien</html>") == []


# ---------- BCEAO (VRAIES pages de liste enregistrées) ----------
def test_bceao_taux_listing_real():
    items = brvm_docs.parse_listing(read("bceao_taux_directeurs.html"), "https://www.bceao.int/fr/documents/taux-directeurs-de-la-bceao")
    taux = [i for i in items if "TAUX%20D%27INTERET" in i["url"]]
    assert len(taux) == 15
    dec = next(i for i in taux if "DECEMBRE%202023" in i["url"])
    assert dec["url"].startswith("https://www.bceao.int/sites/default/files/2024-01/")
    assert dec["title"] == "Taux d'intérêt de la BCEAO - Décembre 2023" and dec["published_at"] == datetime(2024, 1, 5)


def test_bceao_adjudications_listing_real():
    items = brvm_docs.parse_listing(read("bceao_marche_monetaire.html"), "https://www.bceao.int/fr/appels-offres/marche-mon%C3%A9taire")
    adj = [i for i in items if "appel%20d%27offres" in i["url"] or "Adjudication" in i["url"]]
    assert len(adj) >= 8 and all(i["published_at"] is None or i["published_at"].year == 2026 for i in adj)
    assert any("45/H/2026" in i["title"] for i in adj)


def test_french_dates():
    assert brvm_docs._guess_date("x.pdf", "08 décembre 2023 Télécharger") == datetime(2023, 12, 8)
    assert brvm_docs._guess_date("x.pdf", "17 Novembre 2023") == datetime(2023, 11, 17)
    assert brvm_docs._guess_date("20261115_avis.pdf", "") == datetime(2026, 11, 15)


def test_bceao_step_registered():
    assert "bceao" in pipeline.RUNNERS and "bceao" in pipeline.STEPS


# ---------- BCEAO : extraction des séries (VRAIS PDF) ----------
def _pdf_text(name):
    return brvm_docs.extract_pdf_text((FIX / name).read_bytes())


def test_bceao_taux_directeurs_real_pdf():
    from app.collectors import bceao_rates as b
    kind, p = b.parse_text(_pdf_text("bceao_taux_2023_12.pdf"))
    assert kind == "taux_directeurs" and p.skipped == 0
    val = {(r["series"], r["obs_date"].isoformat()): r["value"] for r in p.rows}
    assert val[("bceao_taux_min_soumission", "2023-03-16")] == 3.0 and val[("bceao_taux_pret_marginal", "2023-03-16")] == 5.0
    assert val[("bceao_taux_min_soumission", "2023-12-16")] == 3.5 and val[("bceao_taux_pret_marginal", "2023-12-31")] == 5.5
    assert val[("bceao_taux_marginal_injection", "2023-12-26")] == 5.3
    assert val[("bceao_tmm_mensuel", "2023-12-31")] == 4.4959 and val[("bceao_tmm_mensuel", "2022-12-31")] == 2.629
    assert sum(1 for r in p.rows if r["series"] == "bceao_tmm_mensuel") == 13


def test_bceao_interbancaire_real_pdf():
    from app.collectors import bceao_rates as b
    kind, p = b.parse_text(_pdf_text("bceao_interbancaire_2026.pdf"))
    assert kind == "interbancaire" and p.skipped == 0
    weeks = {r["obs_date"] for r in p.rows}
    assert len(weeks) == 45 and min(weeks).isoformat() == "2026-01-12" and max(weeks).isoformat() == "2026-11-16"
    val = {(r["series"], r["obs_date"].isoformat()): r["value"] for r in p.rows}
    assert val[("interbancaire_montant_1j", "2026-01-12")] == 7100 and val[("interbancaire_taux_1s", "2026-01-12")] == 5.19
    assert val[("interbancaire_montant_total", "2026-01-12")] == 583599 and val[("interbancaire_encours", "2026-01-12")] == 1109865
    assert ("interbancaire_taux_3m", "2026-01-12") not in val          # montant nul : pas de taux inventé
    assert val[("interbancaire_taux_moyen_pondere", "2026-01-12")] == pytest.approx(5.4486, abs=1e-4)


def test_bceao_line_with_wrong_total_is_skipped():
    from app.collectors import bceao_rates as b
    line = ("06/01/2026 AU 12/01/2026 7 100 4,71% 332 710 5,19% 191 399 5,79% 42 390 5,99% "
            "0 0,00% 10 000 5,75% 0 0,00% 0 0,00% 999 999 407 509 1 109 865")
    p = b.parse_interbancaire("EVOLUTION DES OPERATIONS SUR LE MARCHE INTERBANCAIRE\n" + line)
    assert p.rows == [] and p.skipped == 1


def test_macro_import_idempotent_and_step(db):
    from app.collectors import bceao_rates as b
    from app.models import MacroObservation
    from app.pipeline.loaders import upsert_macro
    rows = b.parse_text(_pdf_text("bceao_taux_2023_12.pdf"))[1].rows
    assert upsert_macro(db, rows) == len(rows)
    assert upsert_macro(db, rows) == 0
    assert db.scalar(select(func.count()).select_from(MacroObservation)) == len(rows)
    # étape « macro » : lit le texte des documents BCEAO déjà en base
    db.add(Document(source="bceao", doc_type="bceao_interbancaire", url="https://x/interb.pdf", title="t",
                    text=_pdf_text("bceao_interbancaire_2026.pdf")))
    db.commit()
    r = pipeline.run_steps(db, ["macro"])[0]
    assert r["status"] == "ok" and r["n"] > 700


# ---------- Site lent : une page en échec n'annule pas le reste ----------
def test_listing_page_failure_is_partial_not_fatal(db):
    pdf = make_pdf("Avis")
    class Lent(FakeFetcher):
        def get(self, url, **kw):
            if "page=1" in url:
                self.calls.append(url)
                raise TimeoutError("lent")
            return super().get(url, **kw)

    f = Lent({"https://www.brvm.org/fr/avis": FakeResp(text=LIST), ".pdf": FakeResp(content=pdf)})
    errs: list[str] = []
    n = brvm_docs.collect_documents(db, f, "avis", "https://www.brvm.org/fr/avis", pages=3, errors=errs)
    assert n == 2 and len(errs) == 1 and "page 1" in errs[0]


def test_step_bceao_partial_status(db, monkeypatch):
    def fake_collect(db_, fetcher, doc_type, url, pages=1, source="brvm", download=True, max_new=None, errors=None):
        if doc_type == "bceao_taux_directeurs":
            errors.append("taux_directeurs page 5 (ReadTimeout)")
            return 3
        return 0
    monkeypatch.setattr(brvm_docs, "collect_documents", fake_collect)
    res = pipeline.run_steps(db, ["bceao"], fetcher=object())[0]
    assert res["status"] == "partiel" and res["n"] == 3


def test_step_bceao_all_unreachable_is_error(db, monkeypatch):
    def fake_collect(db_, fetcher, doc_type, url, errors=None, **kw):
        errors.append(f"{doc_type} page 0 (ReadTimeout)")
        return 0
    monkeypatch.setattr(brvm_docs, "collect_documents", fake_collect)
    assert pipeline.run_steps(db, ["bceao"], fetcher=object())[0]["status"] == "erreur"


def test_fetcher_circuit_breaker(monkeypatch):
    import requests
    from app.collectors import http
    from app.scrapers.base import BaseScraper

    calls = []

    def boom(self, url):
        calls.append(url)
        raise requests.ReadTimeout("lent")
    monkeypatch.setattr(BaseScraper, "get", boom)
    f = http.Fetcher()
    for _ in range(3):
        with pytest.raises(requests.ReadTimeout):
            f.get("https://www.bceao.int/a")
    with pytest.raises(http.HoteInjoignable):
        f.get("https://www.bceao.int/b")
    assert len(calls) == 3                       # le 4e appel n'a pas attendu le réseau
    monkeypatch.setattr(BaseScraper, "get", lambda self, url: "ok")
    assert f.get("https://autre.site/x") == "ok"  # un autre hôte reste utilisable


def test_macro_reports_skip_reasons(db, monkeypatch):
    from app.collectors import bceao_rates
    db.add(Document(source="bceao", doc_type="interbancaire", url="https://x/doc.pdf", title="t", text="t"))
    db.commit()
    monkeypatch.setattr(bceao_rates, "parse_text", lambda t: ("interbancaire", bceao_rates.Parsed(
        skipped=2, skip_details=[("pas 8 couples montant/taux", "ligne a"), ("pas 8 couples montant/taux", "ligne b")])))
    res = pipeline.run_steps(db, ["macro"], fetcher=object())[0]
    assert res["status"] == "partiel" and "pas 8 couples montant/taux: 2" in res["message"]


def test_interbancaire_partial_week_keeps_totals_only():
    from app.collectors import bceao_rates
    nb = " "
    line = (f"31/12/2024 AU 06/01/2025 177{nb}570 6,12% 325{nb}808 6,40% 125{nb}163 6,29% 23{nb}448 6,72% "
            f"651{nb}989 491{nb}640 762{nb}534")
    text = "EVOLUTION DES OPERATIONS SUR LE MARCHE INTERBANCAIRE\n" + line
    kind, parsed = bceao_rates.parse_text(text)
    assert kind == "interbancaire" and parsed.skipped == 0
    got = {r["series"]: r["value"] for r in parsed.rows}
    assert got["interbancaire_montant_total"] == 651989 and got["interbancaire_encours"] == 762534
    assert not any(k.startswith("interbancaire_montant_1") for k in got)          # pas de maturité devinée
    assert round(got["interbancaire_taux_moyen_pondere"], 2) == 6.31


def test_interbancaire_dash_means_zero_and_bad_values_dont_crash():
    from app.collectors import bceao_rates
    nb = " "
    head = "EVOLUTION DES OPERATIONS SUR LE MARCHE INTERBANCAIRE\n"
    ok = f"07/01/2025 AU 13/01/2025 100 5,00% 200 6,00% 300 - 0"
    kind, p = bceao_rates.parse_text(head + ok)
    assert p.skipped == 0 and {r["series"]: r["value"] for r in p.rows}["interbancaire_encours"] == 0
    bad = "07/01/2025 AU 13/01/2025 100 5,00% 200 6,00% 300 x y"
    _, p = bceao_rates.parse_text(head + bad)      # ne doit pas lever d'exception
    assert p.skipped == 1


def _inter(line):
    from app.collectors import bceao_rates
    return bceao_rates.parse_text("EVOLUTION DES OPERATIONS SUR LE MARCHE INTERBANCAIRE\n" + line)[1]


def test_interbancaire_2024_comma_thousands_dot_decimals():
    p = _inter("02/01/2024 AU 08/01/2024 78,700 5.71% 224,450 5.97% 5,010 6.45% 14,200 6.36% 322,360 238,960 460,925")
    got = {r["series"]: r["value"] for r in p.rows}
    assert p.skipped == 0 and got["interbancaire_montant_total"] == 322360 and got["interbancaire_encours"] == 460925
    assert round(got["interbancaire_taux_moyen_pondere"], 2) == 5.93


def test_interbancaire_space_thousands_total_disambiguated_by_sum():
    p = _inter("31/12/2024 AU 06/01/2025 177 570 6,12% 325 808 6,40% 125 163 6,29% 23 448 6,72% 651 989 491 640 762 534")
    got = {r["series"]: r["value"] for r in p.rows}
    assert p.skipped == 0 and got["interbancaire_montant_total"] == 651989
    assert "interbancaire_encours" not in got        # « 491 640 762 534 » reste ambigu : on ne devine pas


def test_interbancaire_empty_maturities_zeros_before_total():
    p = _inter("13/05/2025 AU 19/05/2025 88 560 5,38% 500 000 5,41% 105 550 6,18% 17 500 6,48% 0 0 711 610 711 610 1 078 975")
    got = {r["series"]: r["value"] for r in p.rows}
    assert p.skipped == 0 and got["interbancaire_montant_total"] == 711610 and got["interbancaire_encours"] == 1078975


def test_interbancaire_rates_only_rows_get_explicit_reason():
    p = _inter("03/01/2023 AU 09/01/2023 3,24% 3,98% 3,72% 3,54% 4,50%")
    assert p.skipped == 1 and p.skip_details[0][0].startswith("taux seuls")


def test_interbancaire_rate_without_amount_before_totals():
    p = _inter("19/08/2025 AU 25/08/2025 165 400 4,42% 414 520 5,20% 153 309 4,93% 29 365 6,35% 18 000 4,34% 5 000 5,65% "
               "0,00% 785 594 649 129 1 046 220")
    got = {r["series"]: r["value"] for r in p.rows}
    assert p.skipped == 0 and got["interbancaire_montant_total"] == 785594


def test_interbancaire_long_rate_rows_have_rates_only_reason():
    p = _inter("31/12/2019 AU 06/01/2020 4,85% 4,78% 5,50% 4,51% 3,81% 5,78% 5,75")
    assert p.skip_details[0][0].startswith("taux seuls")


def test_ocr_text_quality_and_read():
    from app.collectors import ocr

    good = "TOTAL ACTIF 125 000 CAPITAUX PROPRES 40 000 Résultat net 5 000 Dettes financières"
    assert ocr.text_quality(good) > 0.8
    assert ocr.text_quality("x#~ ?? ^^ %% @@ ||| ~~~ ¤¤ ## £$ ¨¨") < 0.5
    assert ocr.text_quality("") == 0.0
    if not ocr.ocr_available():
        return
    import io

    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1400, 200), "white")
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44) \
        if __import__("os").path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") else None
    if font is None:
        return
    ImageDraw.Draw(img).text((20, 60), "TOTAL ACTIF 125 000 Resultat net 5 000", fill="black", font=font)
    assert "TOTAL" in ocr.ocr_image(img).upper()


def test_non_brvm_prefixed_indices_are_typed_as_index():
    from app.pipeline.validation import infer_instrument_type
    from scripts.download_sika_history import INDICES
    for code in ("CAPIBRVM", "SIKAIDX", "SIKATR", "BRVMPA"):
        assert code in INDICES
        assert infer_instrument_type(code) == "indice"
    assert infer_instrument_type("SNTS.SN") == "action"


def test_collect_prices_reprend_apres_coupure_de_connexion(db, monkeypatch):
    """Une coupure de la base pendant un titre est reprise ; si elle persiste, le titre est signalé sans bloquer les autres."""
    from sqlalchemy.exc import OperationalError
    from app.collectors import prices
    from app.models import Instrument
    db.add_all([Instrument(ticker="AAAA.CI", code="AAAA", name="A", instrument_type="action"),
                Instrument(ticker="BBBB.CI", code="BBBB", name="B", instrument_type="action")])
    db.commit()
    monkeypatch.setattr(prices, "sika_ticker_for", lambda t: t)
    appels = {"AAAA.CI": 0, "BBBB.CI": 0}

    def faux(db_, session, inst_id, tk, today, dry_run, bilan):
        appels[tk] += 1
        if tk == "AAAA.CI" and appels[tk] == 1:
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))
        if tk == "BBBB.CI":
            raise OperationalError("SELECT 1", {}, Exception("toujours coupé"))
        bilan["titres"] += 1
        bilan["ajoutes"] += 1

    monkeypatch.setattr(prices, "_un_titre", faux)
    b = prices.collect_prices(db, None, pause=0)
    assert appels == {"AAAA.CI": 2, "BBBB.CI": 3} and b["ajoutes"] == 1 and b["titres"] == 1 and b["echecs"] == ["BBBB.CI"]


def test_prices_ligne_en_direct_remplacee_par_la_collecte_officielle(db, monkeypatch):
    """Une séance écrite par le direct (sika_live) est provisoire : la collecte officielle la remplace, elle ne reste pas à vie."""
    from app.collectors import prices
    from app.models import MarketPrice
    inst = _seed(db)                                # 100 le 18/11 (source « seed »)
    jour = datetime(2026, 11, 19).date()
    db.add(MarketPrice(instrument_id=inst.id, session_date=jour, open=100, high=101, low=100, close=101.0, volume=5, source="sika_live"))
    db.commit()
    sika = _sika_df([("2026-11-18", 100, 100, 100, 100, 10), ("2026-11-19", 100, 103, 99, 102, 50), ("2026-11-20", 102, 104, 101, 103, 60)])
    monkeypatch.setattr(prices, "get_full_history", lambda *a, **k: sika)
    monkeypatch.setattr(prices, "sika_ticker_for", lambda t: "SNTS.sn")
    b = prices.collect_prices(db, None, today=datetime(2026, 11, 21).date())
    assert b["ajoutes"] == 2
    ligne = db.scalar(select(MarketPrice).where(MarketPrice.session_date == jour))
    assert ligne.source == "sika_api" and ligne.close == 102.0 and ligne.volume == 50
