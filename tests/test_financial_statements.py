import io
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.collectors import brvm_docs, pipeline
from app.collectors.financial_statements import SEP, code_from_title, extract_layout_text, numbers_in, parse_statement
from app.main import app
from app.models import BalanceSheet, Document, FinancialStatement
from app.pipeline import balance_sheets
from app.pipeline.loaders import upsert_prices
from app.pipeline.validation import clean_prices
from tests.conftest import synthetic_prices

TITLE = "SUCRIVOIRE CI : Etats financiers - Exercice 2025 - (Annule et remplace le précédent)"
# Mise en page à colonnes séparées (extraction PyMuPDF) : valeurs de la page publiée (XOF), avec codes de référence.
LAYOUT = f"""BILAN AU 31 DECEMBRE 2025 {SEP} 2025 {SEP} 2024
AZ ACTIF IMMOBILISE {SEP} 83 125 331 794 {SEP} 74 168 602 357
BK Trésorerie-Actif {SEP} 4 513 670 176 {SEP} 4 744 389 947
BZ TOTAL ACTIF {SEP} 146 852 084 757 {SEP} 123 092 041 899
CAPITAUX PROPRES ET RESSOURCES ASSIMILEES
Total capitaux propres (CP) {SEP} 13 822 035 189 {SEP} 19 953 835 415
DD Total dettes financières et ressources assimilées {SEP} 69 108 844 430 {SEP} 32 078 800 331
DT Trésorerie-Passif {SEP} 11 018 291 667 {SEP} 15 409 329 167
DZ TOTAL PASSIF {SEP} 146 852 084 757 {SEP} 123 092 041 899
XI RESULTAT NET {SEP} (6 131 800 226) {SEP} 2 590 611 302
"""


def test_numbers_in_separated_columns_and_negatives():
    v, amb = numbers_in(f"RESULTAT NET {SEP} (6 131 800 226) {SEP} 2 590 611 302")
    assert v == [-6131800226.0, 2590611302.0] and not amb
    assert numbers_in(f"Résultat {SEP} -35 000 000 {SEP} -44 035 912")[0] == [-35000000.0, -44035912.0]


def test_numbers_in_glued_columns_fallback_is_flagged():
    v, amb = numbers_in("BZ TOTAL ACTIF 146 852 084 757 123 092 041 899")
    assert v == [146852084757.0, 123092041899.0] and amb is True
    v, amb = numbers_in("TOTAL 1 923 122 1 776 443")                      # un groupe de 1 chiffre ne prolonge pas un nombre : coupure sûre
    assert v == [1923122.0, 1776443.0] and amb is False
    assert numbers_in("Total 413 588")[0] == [413588.0] and numbers_in("Total 413 588")[1] is False


def test_parse_statement_syscohada_layout():
    r, why = parse_statement(TITLE, LAYOUT)
    assert why == "ok" and r["year"] == 2025 and r["framework"] == "syscohada" and r["scope"] == "social"
    c, p = r["current"], r["previous"]
    assert c["total_assets"] == pytest.approx(146852.084757) and p["total_assets"] == pytest.approx(123092.041899)
    assert c["equity"] == pytest.approx(13822.035189) and p["equity"] == pytest.approx(19953.835415)
    assert c["financial_debt"] == pytest.approx(69108.84443) and c["cash_assets"] == pytest.approx(4513.670176)
    assert c["cash_liabilities"] == pytest.approx(11018.291667) and c["net_income"] == pytest.approx(-6131.800226)
    assert p["net_income"] == pytest.approx(2590.611302) and r["warnings"] == []


def test_parse_statement_reversed_columns_and_thousands_unit():
    text = (f"Etats financiers (en milliers de FCFA) {SEP} 2024 {SEP} 2025\nTOTAL ACTIF {SEP} 123 092 042 {SEP} 146 852 085\n"
            f"Total capitaux propres {SEP} 19 953 835 {SEP} 13 822 035\nRésultat net {SEP} 2 590 611 {SEP} -6 131 800")
    r, why = parse_statement("Etats financiers - Exercice 2025 - X", text)
    assert why == "ok" and r["current"]["total_assets"] == pytest.approx(146852.085) and r["previous"]["equity"] == pytest.approx(19953.835)
    assert r["current"]["net_income"] == pytest.approx(-6131.8)


def test_parse_statement_unit_deduced_without_mention():
    text = f"TOTAL ACTIF {SEP} 146 852 {SEP} 123 092\nTotal capitaux propres {SEP} 13 822 {SEP} 19 953"   # millions de FCFA sans mention
    r, why = parse_statement("Etats financiers - Exercice 2025 - X", text)
    assert why == "ok" and r["current"]["total_assets"] == pytest.approx(146852.0)


def test_parse_statement_numbers_on_following_line_and_note_columns():
    text = f"BZ TOTAL ACTIF\n{SEP} 146 852 084 757 {SEP} 123 092 041 899\nTotal capitaux propres {SEP} 12 {SEP} 13 822 035 189 {SEP} 19 953 835 415"
    r, why = parse_statement("Etats financiers - Exercice 2025 - X", text)     # « 12 » = numéro de note : écarté
    assert why == "ok" and r["current"]["equity"] == pytest.approx(13822.035189)


def test_parse_statement_skips_and_guards():
    assert parse_statement("X : Etats financiers - 1er semestre 2026", LAYOUT) == (None, "période intermédiaire")
    assert parse_statement("X : Etats financiers", "rien du tout")[1] == "exercice introuvable"
    assert parse_statement("X : Etats financiers - Exercice 2025", "TOTAL ACTIF " + SEP + " 100 " + SEP + " 90")[1].startswith("total actif ou")
    bad = f"TOTAL ACTIF {SEP} 146 852 084 757 {SEP} 1\nTotal capitaux propres {SEP} 999 852 084 757 {SEP} 1"
    assert parse_statement("X - Exercice 2025", bad)[1] == "capitaux propres incohérents"   # CP > total actif : écarté, pas stocké


def test_framework_and_scope_detection():
    r, _ = parse_statement("Etats financiers consolidés IFRS - Exercice 2025 - X", LAYOUT)
    assert r["framework"] == "ifrs" and r["scope"] == "consolide"
    bank = LAYOUT.replace("ACTIF IMMOBILISE", "PRODUIT NET BANCAIRE")
    assert parse_statement("X : Etats financiers - Exercice 2025", bank)[0]["framework"] == "bancaire"


def test_code_from_title():
    assert code_from_title(TITLE) == "SCRC"
    assert code_from_title("FILTISAC CI : Etats financiers - Exercice 2025") == "FTSC"
    assert code_from_title("VIVO ENERGY : Etats financiers - Exercice 2025") == "SHEC"
    assert code_from_title("TOTALENERGIES MARKETING CI : Etats financiers approuvés - Exercice 2025") == "TTLC"
    assert code_from_title("Etats financiers SYSCOHADA et IFRS - Exercice 2025 - CIE CI") == "CIEC"
    assert code_from_title("CRRH-UEMOA : Etats financiers - Exercice 2025") is None      # non cotée

def test_extract_layout_text_from_real_pdf_separates_columns():
    pytest.importorskip("pymupdf")
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 9)
    c.drawString(40, 780, "BILAN AU 31 DECEMBRE 2025")
    for y, (label, a, b) in zip((750, 735, 720), [("BZ TOTAL ACTIF", "146 852 084 757", "123 092 041 899"),
                                                  ("Total capitaux propres (CP)", "13 822 035 189", "19 953 835 415"),
                                                  ("RESULTAT NET", "(6 131 800 226)", "2 590 611 302")]):
        c.drawString(40, y, label); c.drawRightString(400, y, a); c.drawRightString(520, y, b)
    c.save()
    text = extract_layout_text(buf.getvalue())
    assert f"146 852 084 757 {SEP} 123 092 041 899" in text
    r, why = parse_statement("SUCRIVOIRE CI : Etats financiers - Exercice 2025", text)
    assert why == "ok" and r["current"]["net_income"] == pytest.approx(-6131.800226) and r["warnings"] == []


# --------------------------------------------------------------------------- collecte, choix, base
LISTING = """<html><body><div><h2><a href="/fr/filtisac-ci-etats-financiers-exercice-2025">FILTISAC CI : Etats financiers - Exercice 2025</a></h2>
<a href="/fr/filtisac-ci-etats-financiers-exercice-2025" title="x">Lire la suite</a></div>
<h2><a href="/fr/type-document/etats-financiers?page=1">suivant</a></h2>
<h2><a href="/fr/sucrivoire-ci-etats-financiers-exercice-2025">SUCRIVOIRE CI : Etats financiers - Exercice 2025</a></h2></body></html>"""
ARTICLE = '<html><body><a href="/sites/default/files/20260430_-_etats_financiers_syscohada_-_exercice_2025_-_filtisac_ci.pdf">Télécharger</a></body></html>'


def test_parse_article_listing_ignores_pagination_links():
    items = brvm_docs.parse_article_listing(LISTING, "https://www.brvm.org/fr/type-document/etats-financiers")
    assert [i["title"] for i in items] == ["FILTISAC CI : Etats financiers - Exercice 2025", "SUCRIVOIRE CI : Etats financiers - Exercice 2025"]
    assert items[0]["url"] == "https://www.brvm.org/fr/filtisac-ci-etats-financiers-exercice-2025"


def test_collect_financial_statements_follows_article_to_pdf(db, monkeypatch):
    monkeypatch.setattr(brvm_docs, "extract_text_or_ocr", lambda data: ("TEXTE", False))

    class Resp:
        def __init__(self, text="", content=b"%PDF"):
            self.text, self.content = text, content

    class Fetcher:
        def __init__(self): self.calls = []

        def get(self, url):
            self.calls.append(url)
            if url.endswith("etats-financiers"):
                return Resp(LISTING)
            if "filtisac" in url and url.endswith("2025"):
                return Resp(ARTICLE)
            if url.endswith(".pdf"):
                return Resp()
            return Resp("<html></html>")        # l'article de Sucrivoire n'a pas de PDF : ignoré sans erreur

    f = Fetcher()
    assert brvm_docs.collect_financial_statements(db, f, pages=1) == 1
    d = db.query(Document).one()
    assert d.doc_type == "etats_financiers" and d.title.startswith("FILTISAC") and d.published_at == datetime(2026, 4, 30) and d.text == "TEXTE"
    assert brvm_docs.collect_financial_statements(db, Fetcher(), pages=1) == 0     # déjà en base : pas de nouveau téléchargement


def _doc(db, title, text, when, ticker=None):
    db.add(Document(source="brvm", doc_type="etats_financiers", url=f"u/{title}/{when}", title=title, text=text, published_at=when, ticker=ticker))


def _seed_company(db, tickers=("SCRC.CI",)):
    clean, _ = clean_prices(__import__("pandas").concat([synthetic_prices(60, t, seed=i + 1) for i, t in enumerate(tickers)]))
    upsert_prices(db, clean, "test")


def test_run_prefers_current_column_replacement_and_sika_match(db):
    _seed_company(db)
    db.add(FinancialStatement(ticker="SCRC.CI", year=2025, net_income=-6131.8))
    cur = LAYOUT
    consolidated = LAYOUT.replace("(6 131 800 226)", "(9 999 000 000)").replace("Total capitaux propres (CP)", "Total capitaux propres (CP)")
    # état 2025 social (colle à Sika), état 2025 « consolidé » au résultat différent, et état 2026 dont la colonne N-1 = 2025
    _doc(db, TITLE, cur, datetime(2026, 5, 1))
    _doc(db, "SUCRIVOIRE CI : Etats financiers consolidés - Exercice 2025", consolidated, datetime(2026, 5, 2))
    _doc(db, "SUCRIVOIRE CI : Etats financiers - Exercice 2026", LAYOUT.replace("DECEMBRE 2025 ¦ 2025 ¦ 2024", "DECEMBRE 2026 ¦ 2026 ¦ 2025").replace("146 852 084 757", "150 852 084 757").replace("13 822 035 189", "14 822 035 189"), datetime(2027, 4, 1))
    db.commit()
    rep = balance_sheets.run(db)
    rows = {b.year: b for b in db.query(BalanceSheet).all()}
    assert set(rows) == {2024, 2025, 2026} and rep["n_docs"] == 3
    assert rows[2025].net_income == pytest.approx(-6131.800226) and rows[2025].doc_url.endswith("2026-05-01 00:00:00")   # l état « social » colle à Sika, pas le consolidé
    assert rows[2025].from_previous_column is False and rows[2024].from_previous_column is True   # 2024 vient de la colonne N-1
    assert balance_sheets.run(db)["changed"] == 0                                                   # idempotent


def test_run_reports_unlinked_interim_and_ocr(db):
    _seed_company(db)
    _doc(db, "CRRH-UEMOA : Etats financiers - Exercice 2025", LAYOUT, datetime(2026, 5, 1))
    _doc(db, "SUCRIVOIRE CI : Etats financiers - 1er semestre 2026", LAYOUT, datetime(2026, 9, 1))
    db.add(Document(source="brvm", doc_type="etats_financiers", url="scan", title="X", text="", needs_ocr=True))
    db.commit()
    rep = balance_sheets.run(db)
    assert rep["n_rows"] == 0 and rep["skipped"]["société non reconnue"] == 1 and rep["skipped"]["période intermédiaire"] == 1
    assert rep["unlinked"] == ["CRRH-UEMOA : Etats financiers - Exercice 2025"] and rep["ocr_pending"] == 1


def test_step_registered_on_demand_only():
    assert "etats_financiers" in pipeline.RUNNERS and "etats_financiers" not in pipeline.STEPS


# --------------------------------------------------------------------------------------------- ratios API
@pytest.fixture()
def client(db):
    return TestClient(app)


def _bs(ticker, year, **kw):
    base = dict(total_assets=146852.0, equity=13822.0, financial_debt=69109.0, cash_assets=4514.0, cash_liabilities=11018.0, net_income=-6131.8)
    base.update(kw)
    return BalanceSheet(ticker=ticker, year=year, framework="syscohada", scope="social", from_previous_column=False, **base)


def test_fundamentals_balance_ratios(client, db):
    _seed_company(db)
    db.add_all([_bs("SCRC.CI", 2024, total_assets=123092.0, equity=19954.0, financial_debt=32079.0, cash_assets=4744.0, cash_liabilities=15409.0, net_income=2590.6),
                _bs("SCRC.CI", 2025)])
    db.commit()
    j = client.get("/fundamentals/SCRC.CI").json()
    assert j["available"] is True and j["balance_hint"] is None             # pas de chiffres Sika : historique reconstitué des bilans
    y24 = j["years"][0]                                                      # exercice absent de Sika : résultat net du PDF, rien d'estimé
    assert y24["year"] == 2024 and y24["net_income"] == pytest.approx(2590.6) and y24["revenue"] is None
    assert y24["eps"] is None and y24["net_margin"] is None and y24["source"] == "bilan PDF" and j["per"] is None
    b25 = j["balance"][-1]
    assert b25["year"] == 2025 and b25["roe_basis"] == "moyenne"
    assert b25["roe"] == pytest.approx(-6131.8 / ((13822 + 19954) / 2) * 100)
    assert b25["roa"] == pytest.approx(-6131.8 / 146852 * 100) and b25["equity_ratio"] == pytest.approx(13822 / 146852 * 100)
    assert b25["debt_to_equity"] == pytest.approx(69109 / 13822) and b25["leverage"] == pytest.approx(146852 / 13822)
    assert b25["net_debt"] == pytest.approx(69109 + 11018 - 4514) and b25["net_debt_to_equity"] == pytest.approx((69109 + 11018 - 4514) / 13822)
    b24 = j["balance"][0]
    assert b24["roe_basis"] == "fin d'exercice" and b24["roe"] == pytest.approx(2590.6 / 19954 * 100)


def test_balance_negative_equity_bank_and_pdf_vs_sika_note(client, db):
    _seed_company(db)
    db.add(FinancialStatement(ticker="SCRC.CI", year=2025, revenue=80568.0, net_income=-3000.0, eps=-10.0))
    db.add(_bs("SCRC.CI", 2025, equity=-500.0, financial_debt=None))
    db.commit()
    j = client.get("/fundamentals/SCRC.CI").json()
    b = j["balance"][0]
    assert j["available"] and b["roe"] is None and b["debt_to_equity"] is None and b["net_debt"] is None   # banque / CP négatifs
    assert "négatifs" in b["note"] and "Sika" in b["note"]                                                    # et écart PDF/Sika signalé
    assert j["balance_hint"] is None


def test_fundamentals_balance_hint_when_missing(client, db):
    _seed_company(db)
    db.add(FinancialStatement(ticker="SCRC.CI", year=2025, revenue=1000.0, net_income=100.0, eps=10.0))
    db.commit()
    j = client.get("/fundamentals/SCRC.CI").json()
    assert j["balance"] == [] and "etats_financiers" in j["balance_hint"]


def test_overview_includes_roe(client, db):
    _seed_company(db)
    db.add(FinancialStatement(ticker="SCRC.CI", year=2025, revenue=1000.0, net_income=100.0, eps=10.0))
    db.add(_bs("SCRC.CI", 2025, net_income=100.0, equity=1000.0, financial_debt=500.0))
    db.commit()
    r = client.get("/fundamentals").json()[0]
    assert r["roe"] == pytest.approx(10.0) and r["debt_to_equity"] == pytest.approx(0.5)


def test_clean_text_removes_nul_bytes():
    from app.collectors.brvm_docs import clean_text
    assert clean_text("abc\x00def\x00") == "abcdef"
    assert clean_text(None) == ""


def test_unreliable_reading_is_dropped_and_stale_rows_purged(db):
    _seed_company(db)
    bad = LAYOUT.replace(f"DZ TOTAL PASSIF {SEP} 146 852 084 757", f"DZ TOTAL PASSIF {SEP} 99 852 084 757")  # le passif ne boucle plus avec l'actif
    _doc(db, TITLE, bad, datetime(2026, 5, 1))
    db.add(BalanceSheet(ticker="SCRC.CI", year=2025, total_assets=1.0, equity=1.0))   # ancienne lecture, maintenant écartée
    db.commit()
    rep = balance_sheets.run(db)
    assert rep["n_rows"] == 0 and db.query(BalanceSheet).count() == 0
    assert any("à vérifier" in k for k in rep["skipped"])


# ---------------------------------------------------------------- reconnaissance des titres, unités, garde-fous
def test_company_from_title_forms():
    from app.collectors.financial_statements import code_from_title as c
    assert c("Etats financiers approuvés - SODE CI - Exercice 2015") == "SDCC"
    assert c("SOCIETE GENERALE CI : Etats financiers exercice 2019") == "SGBC"
    assert c("Etats financiers provisoires - BANK OF AFRICA NG - Exercice 2013.") == "BOAN"
    assert c("BOLLORE TRANS.LOG : Etats Financiers") == "SDSC"
    assert c("Etats financiers Exercice2016 - CIE") == "CIEC"
    assert c("Etats financiers approuvés - MOVIS CI - Exercice 2010") is None      # non cotée : volontairement non liée


def test_numbered_label_is_read():
    from app.collectors.financial_statements import parse_statement
    text = ("BILAN AU 31 DECEMBRE 2018 en francs CFA\n"
            "EE TOTAL DE L'ACTIF 455 293 722 326 | 484 978 582 378\n"
            "9 CAPITAUX PROPRES ET RESSOURCES ASSIMILEES | 36 901 184 142 | 38 117 611 026 |\n"
            "BBES TOTAL DU PASSIF 455 293 722 326 | 484 978 582 378\n")
    res, why = parse_statement("BOA MALI : Etats financiers Exercice 2018", text)
    assert res is not None, why
    assert res["current"]["total_assets"] == pytest.approx(455_293.722326, rel=1e-6)
    assert res["current"]["equity"] == pytest.approx(36_901.184142, rel=1e-6)


def test_units_harmonized_and_absurd_equity_rejected():
    from app.pipeline.balance_sheets import harmonize_units, unreliable_reason

    def rec(year, ta, eq=None):
        return {"ticker": "X.CI", "year": year, "rank": (0,), "warnings": [], "data": {"total_assets": ta, "equity": eq or ta * 0.4}}
    rs = [rec(2020, 900_000), rec(2021, 1_000_000), rec(2022, 1_100_000), rec(2023, 1_200_000), rec(2024, 1_300),  # milliards lus comme des millions
          rec(2019, 25)]                                                                                            # irrécupérable
    out, sk = harmonize_units(rs)
    by = {r["year"]: r for r in out}
    assert by[2024]["data"]["total_assets"] == pytest.approx(1_300_000) and any("unité corrigée" in w for w in by[2024]["warnings"])
    assert 2019 not in by and sk["unité incohérente avec les autres exercices du titre"] == 1
    assert unreliable_reason({"total_assets": 368_638, "equity": -5_807_345}, [])
    assert unreliable_reason({"total_assets": 381_718, "equity": 27}, [])
    assert unreliable_reason({"total_assets": 381_718, "equity": 150_000}, []) is None


def test_unit_fixed_from_reference_net_income_and_general_total():
    from app.collectors.financial_statements import parse_statement
    from app.pipeline.balance_sheets import harmonize_units
    r = {"ticker": "ORAC.CI", "year": 2022, "rank": (0,), "warnings": [], "ref_ni": 32_000.0,
         "data": {"total_assets": 2_018.0, "equity": 643.0, "net_income": 32.0}}
    out, _ = harmonize_units([r])          # un seul exercice : seule la référence Sika peut corriger
    assert out[0]["data"]["total_assets"] == pytest.approx(2_018_000.0)
    text = ("BILAN AU 31 DECEMBRE 2015 en francs CFA\n"
            "TOTAL GÉNÉRAL ACTIF ¦ 191 090 331 705 ¦ 165 346 849 657\n"
            "TOTAL CAPITAUX PROPRES ¦ 84 542 042 013 ¦ 66 923 591 383\n"
            "TOTAL GÉNÉRAL PASSIF ¦ 191 090 331 705 ¦ 165 346 849 657\n")
    res, why = parse_statement("Etats financiers provisoires - SOLIBRA CI - Exercice 2015", text)
    assert res is not None, why
    assert res["current"]["total_assets"] == pytest.approx(191_090.331705, rel=1e-6)


def test_two_sided_balance_sheet_and_decimal_billions():
    from app.collectors.financial_statements import parse_statement
    side = ("BILAN AU 31 DECEMBRE 2025 en millions de francs CFA\n"
            "Immobilisations ¦ 9 214 ¦ 8 083 ¦ Capital ¦ 3 000 ¦ 3 000\n"
            "9 ¦ COMPTES DE REGULARISATION ¦ 4 410 ¦ 3 818 ¦ 9 ¦ CAPITAUX PROPRES ET RESSOURCES ASSIMILEES ¦ 5 916 ¦ 5 215\n"
            "TOTAL ACTIF ¦ 79 555 ¦ 74 195 ¦ TOTAL PASSIF ¦ 79 555 ¦ 74 195\n")
    res, why = parse_statement("SAFCA CI : Etats financiers - Exercice 2025", side)
    assert res is not None, why
    assert res["current"]["equity"] == pytest.approx(5_916) and res["current"]["total_assets"] == pytest.approx(79_555)
    big = ("Etats financiers consolidés 2024 (en milliards de FCFA)\n"
           "Total de l’actif ¦ 2 309,1 ¦ 2 074,7 ¦ 234,4 ¦ 11,3%\n"
           "Total capitaux propres ¦ 713,8 ¦ 724,0 ¦ (10,2) ¦ (1,4,%)\n"
           "Total du passif et des capitaux propres ¦ 2 309,1 ¦ 2 074,7 ¦ 234,4 ¦ 11,3%\n")
    res, why = parse_statement("ORANGE CÔTE D'IVOIRE : Etats financiers - Exercice 2024", big)
    assert res is not None, why
    assert res["current"]["total_assets"] == pytest.approx(2_309_100) and res["current"]["equity"] == pytest.approx(713_800)
    assert res["previous"]["total_assets"] == pytest.approx(2_074_700)


def test_delta_columns_and_passif_variants():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN AU 31 DECEMBRE 2020 en millions de francs CFA\n"
           "TOTAL DE L'ACTIF ¦ 608 499 ¦ 686 536 ¦ 78 037 ¦ 12,8%\n"
           "TOTAL DU PASSIF ¦ 608 499 ¦ 686 536 ¦ 78 037 ¦ 12,8%\n"
           "CAPITAUX PROPRES ¦ 60 000 ¦ 70 000 ¦ 10 000 ¦ 16,7%\n")
    res, why = parse_statement("BOA CÔTE D'IVOIRE : Etats Financiers - Exercice 2020", txt)
    assert res is not None, why
    assert res["current"]["total_assets"] == pytest.approx(686_536) and res["previous"]["total_assets"] == pytest.approx(608_499)
    assert not any("total passif" in w for w in res["warnings"])
    brut = ("BILAN AU 31 DECEMBRE 2006 en millions de francs CFA\n"
            "TOTAL ACTIF ¦ 970 015 ¦ 314 707 ¦ 655 308 ¦ 565 849\nTOTAL PASSIF ¦ 655 308 ¦ 565 849\nCAPITAUX PROPRES ¦ 300 000 ¦ 280 000\n")
    res, why = parse_statement("SONATEL SN : Etats financiers - Exercice 2006", brut)
    assert res["current"]["total_assets"] == pytest.approx(655_308) and not res["warnings"]
    eco = ("Etats financiers 2009 en milliers de francs CFA\nTotal Actif ¦ 9 006 523 ¦ 8 306 186\nTotal Passif ¦ 7 770 958 ¦ 7 148 564\n"
           "Total passif et capitaux propres ¦ 9 006 523 ¦ 8 306 186\nTotal capitaux propres ¦ 1 235 565 ¦ 1 157 622\n")
    res, why = parse_statement("ECOBANK TG : Etats financiers - Exercice 2009", eco)
    assert res is not None and not any("total passif" in w for w in res["warnings"])


def test_net_income_reference_fixes_sign_scale_orientation_and_duplicates():
    from app.pipeline.balance_sheets import _fix_orientation, harmonize_units

    def rec(year, ta, ni, ref, eq=None):
        return {"ticker": "X.CI", "year": year, "rank": (0,), "warnings": [], "ref_ni": ref,
                "data": {"total_assets": ta, "equity": eq or ta * 0.4, "net_income": ni}}
    # bon total actif mais résultat net mal lu : le net est écarté, pas le total
    r, _ = harmonize_units([rec(2023, 2_074_719.0, 155.0, 155_835.0)])
    assert r[0]["data"]["total_assets"] == pytest.approx(2_074_719.0) and "net_income" not in r[0]["data"]
    # signe inversé
    r, _ = harmonize_units([rec(2022, 131_000.0, -6_992.0, 6_992.0)])
    assert r[0]["data"]["net_income"] == pytest.approx(6_992.0)
    # le résultat net de référence ancre l'unité ; la médiane ne défait pas la correction
    rs = [rec(2017, 640.0, 10.0, None), rec(2018, 577.0, 12.0, None), rec(2022, 843.0, 20.0, 20_000.0), rec(2023, 939.0, 26.0, 26_000.0)]
    out, _ = harmonize_units(rs)
    assert {r["year"]: r["data"]["total_assets"] for r in out} == {2017: 640_000.0, 2018: 577_000.0, 2022: 843_000.0, 2023: 939_000.0}
    # même total actif deux années de suite : le second est écarté
    out, sk = harmonize_units([rec(2022, 2_252_192.0, 1.0, None), rec(2023, 2_252_192.0, 1.0, None), rec(2024, 3_000_000.0, 1.0, None)])
    assert [r["year"] for r in out] == [2022, 2024] and sum(sk.values()) == 1
    # colonnes N / N-1 inversées
    parsed = {"year": 2006, "current": {"net_income": 17_626.0}, "previous": {"net_income": 20_000.0}, "warnings": []}
    _fix_orientation(parsed, "X.CI", {("X.CI", 2006): 20_000.0, ("X.CI", 2005): 17_626.0})
    assert parsed["current"]["net_income"] == 20_000.0


def test_foreign_currency_statements_are_rejected():
    from app.collectors.financial_statements import parse_statement
    txt = "Consolidated statement in USD million\nTotal assets USD 27 230\nTotal actif ¦ 27 230 ¦ 27 000\nTotal capitaux propres ¦ 1 128 ¦ 1 100\nUS$ dollars"
    assert parse_statement("ECOBANK TRANS. INCORP. : Etats financiers - Exercice 2023", txt) == (None, "devise autre que le FCFA")


def test_gross_amortization_net_columns_keep_their_order():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN 31 DECEMBRE 2005 ¦ 2006\nEXERCICE 2006 ¦ EXERCICE 2005\n"
           "TOTAL ACTIF ¦ 970 015 ¦ 314 707 ¦ 655 308 ¦ 565 849\nTOTAL PASSIF ¦ 655 308 ¦ 565 849\nCAPITAUX PROPRES ¦ 300 000 ¦ 280 000\n")
    res, why = parse_statement("SONATEL SN : Etats financiers - Exercice 2006", txt)
    assert res["year"] == 2006 and res["current"]["total_assets"] > res["previous"]["total_assets"]


def test_income_line_in_francs_while_bilan_in_millions():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN (en millions de FCFA)\nTotal Actif ¦ 271 179 ¦ 258 729\nCapitaux propres ¦ 98 662 ¦ 101 604\n"
           "Résultat net de l'exercice ¦ 1 304 945 653\n")
    r, why = parse_statement("SOLIBRA CI : Etats financiers Exercice 2018", txt)
    assert r, why
    assert round(r["current"]["net_income"]) == 1305


def test_equity_rebuilt_and_total_from_general_total():
    from app.collectors.financial_statements import parse_statement
    small = ("BILAN AU 31/12/2022\nACTIF ¦ 2022 ¦ 2021\nTOTAL ACTIF ¦ 39 705 901 306 ¦ 37 292 681 535\nPASSIF ¦ 2022 ¦ 2021\n"
             "Capital ¦ 4 150 000 000 ¦ 4 150 000 000\nDettes financières et ressources assimilées ¦ 1 202 350 710 ¦ 1 157 557 654\n"
             "Passif circulant ¦ 18 679 538 970 ¦ 13 611 744 394\nTrésorerie - passif ¦ - ¦ -\nTOTAL PASSIF ¦ 39 705 901 306 ¦ 37 292 681 535\n")
    r, why = parse_statement("UNIWAX CI : Etats financiers Exercice 2022", small)
    assert r, why
    assert round(r["current"]["equity"]) == 19824
    only_passif = ("BILAN\nREF ¦ PASSIF ¦ NOTE\nCP ¦ TOTAL CAPITAUX PROPRES ET RESSOURCES ASSIMILEES ¦ 24 619 180 792 ¦ 15 591 475 518\n"
                   "DZ ¦ TOTAL GENERAL ¦ 31 735 934 378 ¦ 34 241 097 739\n")
    r, why = parse_statement("UNIWAX CI : Etats financiers - Exercice 2025", only_passif)
    assert r, why
    assert round(r["current"]["total_assets"]) == 31736


def test_delta_columns_with_extra_variation_blocks_and_lonely_minus():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN\nTOTAL ACTIF ¦ 93 617 296 502 ¦ 91 140 465 068 ¦ 2 476 831 434 ¦ 2,7%\n"
           "Total capitaux propres ¦ 47 448 593 674 ¦ 49 317 798 582 ¦ - ¦ 1 869 204 908 ¦ -3,8% ¦ - ¦ 10 976 163 253 ¦ - ¦ 10 208 719 981 ¦ - ¦ 767 443 272 ¦ 7,52%\n"
           "Résultat net ¦ - ¦ 301 204 908 ¦ 3 147 164 717 ¦ - ¦ 3 448 369 625 ¦ -109,6%\n")
    r, why = parse_statement("SUCRIVOIRE CI : Etats financiers Exercice 2018", txt)
    assert r, why
    assert round(r["current"]["equity"]) == 47449
    assert round(r["current"]["net_income"], 1) == -301.2 and round(r["previous"]["net_income"]) == 3147


def test_lonely_minus_cell_is_the_sign_of_the_next_number():
    from app.collectors.financial_statements import numbers_in
    assert numbers_in("Résultat net ¦ - ¦ 7 953 932 ¦ 2 473 760")[0] == [-7953932.0, 2473760.0]
    assert numbers_in("Avances ¦ - ¦ 2 750 000")[0] == [2750000.0]
    assert numbers_in("Produits ¦ 1 486 205 ¦ -")[0] == [1486205.0]
    assert numbers_in("Impôt ¦ - ¦ 4 000 000 ¦ - ¦ 599 233 952")[0] == [-4000000.0, -599233952.0]


def test_bracket_before_label_and_spaced_apostrophe():
    from app.collectors.financial_statements import parse_statement
    t1 = ("BILAN\nTOTAL GÉNÉRAL ACTIF 87 343 260 234 75 682 250 465\n[TOTAL CAPITAUX PROPRES 40 491 298 910) 34 659 520 375)\n"
          "TOTAL GÉNÉRAL PASSIF 87 343 260 234 75 682 250 465\n")
    r, why = parse_statement("Etats financiers provisoires - SOLIBRA CI - Exercice 2008", t1)
    assert r, why
    assert round(r["current"]["equity"]) == 40491 and round(r["current"]["total_assets"]) == 87343
    t2 = "BILAN\nE90 ¦ TOTAL DE L' ACTIF ¦ 187 871 342 076 ¦ 192 790 915 994\nL80 ¦ CAPITAUX PROPRES ¦ 10 000 000 000 ¦ 9 000 000 000\n"
    r, why = parse_statement("Etats financiers provisoires - BANK OF AFRICA NG - Exercice 2013", t2)
    assert r, why
    assert round(r["current"]["total_assets"]) == 187871


def test_bank_equity_is_the_sum_of_its_components():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN\nProduit net bancaire\nTOTAL ACTIF ¦ 681 753 000 000 ¦ 780 515 000 000\n"
           "Capital ou dotation ¦ 15 000 000 000 ¦ 15 000 000 000\nPrimes liées au capital ¦ 1 000 000 000 ¦ 1 000 000 000\n"
           "Réserves ¦ 30 000 000 000 ¦ 28 000 000 000\nReport à nouveau (+/-) ¦ 2 000 000 000 ¦ 1 000 000 000\n"
           "Résultat de l'exercice (+/-) ¦ 9 000 000 000 ¦ 8 000 000 000\n")
    r, why = parse_statement("Etats financiers approuvés - SGB CI - Exercice 2011", txt)
    assert r, why
    assert round(r["current"]["equity"]) == 57000 and round(r["previous"]["equity"]) == 53000


def test_tiny_financial_debt_is_dropped():
    from app.collectors.financial_statements import parse_statement
    txt = ("BILAN (en millions de FCFA)\nTotal Actif ¦ 87 343 ¦ 75 682\nTotal capitaux propres ¦ 40 491 ¦ 34 659\n"
           "Dettes financières diverses ¦ 13 ¦ 14\n")
    r, _ = parse_statement("SOLIBRA CI : Etats financiers Exercice 2008", txt)
    assert r and "financial_debt" not in r["current"]


def test_bank_two_column_bilan_glued_numbers():
    """Bilan bancaire actif | passif sur la même ligne, « 780 515 TOTAL PASSIF » collé, années « 2 010 ¦ 2 011 »."""
    text = "\n".join([
        "Etats financiers de synthèse au 31/12/2011", "1. BILAN SOCIAL", "(en millions de F CFA)",
        "ACTIF ¦ PASSIF", "2 010 ¦ 2 011 ¦ 2 010 ¦ 2 011",
        "Créances interbancaires ¦ 51 900 ¦ 105 167 Dettes interbancaires ¦ 9 265 ¦ 9 326",
        "Actionnaires ou associés ¦ 0 ¦ 0 Capital ¦ 15 556 ¦ 15 556",
        "Autres actifs ¦ 8 967 ¦ 27 642 Primes liées au capital ¦ 2 429 ¦ 2 429",
        "Comptes d'ordre et divers ¦ 3 712 ¦ 5 760 Réserves ¦ 30 201 ¦ 32 624",
        "Report à nouveau ¦ 66 ¦ 109",
        "Résultat de l'exercice ( + / -) ¦ 16 155 ¦ 15 988",
        "TOTAL ACTIF ¦ 681 753 ¦ 780 515 TOTAL PASSIF ¦ 681 753 ¦ 780 515",
        "Bénéfice de l'exercice ¦ 16 155 ¦ 15 988"])
    res, why = parse_statement("Etats financiers approuvés - SGB CI - Exercice 2011", text)
    assert res, why
    assert res["current"]["total_assets"] == 780515 and res["previous"]["total_assets"] == 681753
    assert res["current"]["equity"] == 15556 + 2429 + 32624 + 109 + 15988
    assert res["previous"]["equity"] == 15556 + 2429 + 30201 + 66 + 16155


def test_scanned_bank_total_from_passif_and_bracket_label():
    """Scan de bilan bancaire sans « ¦ » : « total actif » illisible, « [CAPITAUX PROPRES » précédé d'un crochet."""
    text = "\n".join([
        "BILAN destiné à la publication", "ETAT : NIGER ETABLISSEMENT : BANK OF AFRICA NIGER",
        "Poste HORS BILAN 31/12/2017 31/12/2018",
        "2 DETTES INTERBANCAIRES ET ASSIMILEES 95 813 810 746| 79 956 163 654",
        "3 DETTES A L'EGARD DE LA CLIENTELE 157 828 509 295|176 512 162 930",
        "g [CAPITAUX PROPRES ET RESSOURCES ASSIMILEES 30 354 032 805| 32 716 309 061.",
        "L90 bte TOTAL DU PASSIF L-ZOR alt NE. [293 625 833 209/300 491 015 298",
        "Siège social BANK OF AFRICA-NIGER - Niamey"])
    res, why = parse_statement("BOA NIGER : Etats financiers Exercice 2018", text)
    assert res, why
    assert round(res["current"]["total_assets"]) == 300491 and round(res["current"]["equity"]) == 32716


def test_unlabelled_total_repeated_is_total_assets():
    """Bilan « TOTAL ¦ x ¦ y » sans libellé : le total répété à l'identique (actif = passif) et le plus grand est le total actif."""
    text = "\n".join([
        "BILAN AU 31 DECEMBRE 2009 (en milliers de FCFA)", "ACTIF ¦ 2009 ¦ 2008",
        "Immobilisations financières ¦ 8 936 171 ¦ 8 558 553 ¦ Capitaux propres ¦ 38 000 000 ¦ 36 000 000",
        "TOTAL ¦ 104 912 271 ¦ 104 050 325 ¦ TOTAL ¦ 104 912 271 ¦ 104 050 325",
        "TOTAL ¦ 64 083 737 ¦ 70 639 931 ¦ Frais financiers ¦ -369 712 ¦ -290 199",
        "TOTAL ¦ 33 412 359 ¦ 38 616 190"])
    res, why = parse_statement("Etats financiers approuvés - SDSC - Exercice 2009", text)
    assert res, why
    assert round(res["current"]["total_assets"]) == 104912 and round(res["current"]["equity"]) == 38000
    assert any("TOTAL" in w for w in res["warnings"])


def test_equity_reconstitution_keeps_truncated_cash_liabilities():
    """UNIWAX 2016 : « Trésorerie - passif ¦ 177 599 546 ¦ 2 » (N-1 tronqué) doit tout de même être retranchée pour N."""
    text = "\n".join([
        "BILAN AU 31 DECEMBRE 2016", "ACTIF ¦ 2 016 ¦ 2 015",
        "TOTAL ACTIF ¦ 29 918 909 280 ¦ 24 324 511 919", "PASSIF ¦ 2 016 ¦ 2 015",
        "Capital ¦ 4 150 000 000 ¦ 3 750 000 000", "Primes et réserves ¦ 13 964 652 773 ¦ 2 307 708 033",
        "Résultat net (Bénéfice - Perte) ¦ 4 087 002 631 ¦ 4 357 587 242",
        "Dettes financières et ressources assimilées ¦ 1 874 776 278 ¦ 1 145 186 879",
        "Passif circulant ¦ 5 664 878 052 ¦ 12 764 029 763",
        "Trésorerie - passif ¦ 177 599 546 ¦ 2",
        "TOTAL PASSIF ¦ 29 918 909 280 ¦ 24 324 511 919"])
    res, why = parse_statement("Etats financiers Exercice 2016 - UNIWAX", text)
    assert res, why
    assert round(res["current"]["equity"]) == 22202, res["current"]


def test_equity_reconstitution_truncated_cash_liabilities_other_column():
    """UNIWAX 2015 : « Trésorerie - passif ¦ 2 ¦ 2 728 185 069 » — la colonne N est tronquée, N-1 vaut 2 728 M."""
    text = "\n".join([
        "BILAN AU 31 DECEMBRE 2015", "ACTIF ¦ 2 015 ¦ 2 014",
        "TOTAL ACTIF ¦ 24 324 511 919 ¦ 22 010 767 896", "PASSIF ¦ 2 015 ¦ 2 014",
        "Capital ¦ 3 750 000 000 ¦ 3 750 000 000", "Primes et réserves ¦ 2 307 708 033 ¦ 1 963 108 092",
        "Résultat net (Bénéfice - Perte) ¦ 4 357 587 242 ¦ 2 369 599 941",
        "Dettes financières et ressources assimilées ¦ 1 690 480 120 ¦ 1 156 911 111",
        "Passif circulant ¦ 12 218 736 522 ¦ 10 042 963 683",
        "Trésorerie - passif ¦ 2 ¦ 2 728 185 069",
        "TOTAL PASSIF ¦ 24 324 511 919 ¦ 22 010 767 896"])
    res, why = parse_statement("Etats financiers provisoires - UNIWAX CI - Exercice 2015", text)
    assert res, why
    assert round(res["current"]["equity"]) == 10415, res["current"]
    assert round(res["previous"]["equity"]) == 8083, res["previous"]


FILTISAC_2022 = "\n".join([
    "ETATS FINANCIERS AU 31/12/2022 (en milliers de F.CFA)", "2- BILAN", "ACTIF ¦ PASSIF",
    "Exercice 2022 ¦ Exercice 2021 ¦ Exercice 2022 ¦ Exercice 2021",
    "Immobilisations incorporelles ¦ 1 661 566 ¦ 1 644 092 ¦ Capital social ¦ 8 814 838 ¦ 8 814 838",
    "Immobilisations corporelles ¦ 4 441 771 ¦ 4 936 348 ¦ Primes et réserves ¦ 14 859 631 ¦ 16 135 967",
    "Immobilisations financières ¦ 12 114 096 ¦ 12 291 096 ¦ Résultat net de l'exercice ¦ 153 483 ¦ - ¦ 1 276 336 ¦ Dettes financières ¦ 5 115 509 ¦ 5 080 560",
    "Stocks ¦ 14 175 426 ¦ 18 812 847 ¦ Dettes d'exploitation ¦ 12 383 368 ¦ 14 406 582",
    "Créances et emplois assimilés ¦ 22 183 625 ¦ 16 016 549 ¦ Trésorerie passif ¦ 13 524 680 ¦ 10 579 863",
    "Trésorerie Actif ¦ 275 025 ¦ 40 542",
    "TOTAL ACTIF ¦ 54 851 509 ¦ 53 741 474 ¦ TOTAL PASSIF ¦ 54 851 509 ¦ 53 741 474",
    "3- COMPTE DE RESULTAT", "Résultat Net ¦ 153 483 ¦ - ¦ 1 276 336",
    "5- PROJET D'AFFECTATION DU RESULTAT", "Report à nouveau ¦ - ¦ 1 160 695"])


def test_two_column_bilan_equity_from_parts_when_passif_balances():
    """Filtisac 2022 : pas de « total capitaux propres » ; capital + primes et réserves + résultat, passif bouclé sur le total actif."""
    res, why = parse_statement("FILTISAC CI : Etats financiers exercice 2022", FILTISAC_2022)
    assert res, why
    assert round(res["current"]["equity"]) == 23828, res["current"]
    assert any("passif bouclé" in w for w in res["warnings"])


def test_two_column_bilan_equity_rejected_when_passif_does_not_balance():
    """Même bilan avec une dette qui manque : la somme ne boucle pas, on ne renvoie pas de capitaux propres douteux."""
    bad = FILTISAC_2022.replace("Dettes d'exploitation ¦ 12 383 368 ¦ 14 406 582", "Dettes d'exploitation ¦ 2 383 368 ¦ 4 406 582")
    res, why = parse_statement("FILTISAC CI : Etats financiers exercice 2022", bad)
    assert res is None and "introuvable" in why


def test_two_column_bilan_primes_et_esperluette_reserves():
    """« Primes & réserves » (Vivo Energy) est reconnu comme « primes et réserves » ; le passif boucle sur le total actif."""
    text = "\n".join([
        "BILAN AU 31 DECEMBRE 2012 (en milliers de francs CFA)",
        "Actif (net) ¦ Exercice 2012 ¦ Exercice 2011 ¦ Passif ¦ Exercice 2012 ¦ Exercice 2011",
        "Immobilisations corporelles ¦ 60 000 ¦ 55 000 Capital ¦ 10 000 ¦ 10 000",
        "Stocks ¦ 40 000 ¦ 38 000 Primes & réserves ¦ 20 000 ¦ 18 000",
        "Créances ¦ 50 000 ¦ 45 000 Résultat de l'exercice ¦ 5 000 ¦ 4 000",
        "Trésorerie actif ¦ 50 000 ¦ 40 000 Dettes financières ¦ 30 000 ¦ 28 000",
        " Passif circulant ¦ 135 000 ¦ 118 000",
        "Total actif ¦ 200 000 ¦ 178 000 Total passif ¦ 200 000 ¦ 178 000"])
    res, why = parse_statement("Etats financiers - SHELL CI - Exercice 2012", text)
    assert res, why
    assert round(res["current"]["equity"]) == 35000, res["current"]


def test_variation_column_is_not_read_as_an_exercise():
    """SDSC 2005 : colonnes « N, N-1, Variation » : on ne doit pas prendre (N-1, variation) comme (N, N-1)."""
    text = """Société Anonyme avec Conseil d'Administration au Capital de 5 997 420 000 F.CFA
ETATS FINANCIERS DE SYNTHESE AU 31/12/2005 (en milliers de fcfa)
BILAN AU 31 DECEMBRE 2005 (milliers de F.CFA) ¦ Autres achats ¦ 3,313,684 ¦ 3,238,197 ¦ 75,487
ACTIF ¦ Exercice 2005 ¦ Exercice 2004 ¦ Variation ¦ variation de stock ¦ 300 ¦ 0 ¦ 300
TOTAL de l'ACTIF ¦ 59,844,464 ¦ 54,840,039 ¦ 5,004,425 ¦ Tranfert de charges ¦ 294,209 ¦ 14,105 ¦ 280,104
PASSIF ¦ Exercice 2005 ¦ Exercice 2004 ¦ Variation
Montants nets ¦ Montants nets ¦ Résultat d'exploitation ¦ 3,827,216 ¦ 4,830,565 ¦ -1,003,349
Capital social ¦ 5,997,420 ¦ 5,997,420 ¦ 0 ¦ Produits financiers ¦ 807,475 ¦ 332,890 ¦ 474,585
Primes et réserves ¦ 10,940,485 ¦ 9,747,555 ¦ 1,192,930 ¦ Charges financières ¦ 455,926 ¦ 621,310 ¦ -165,384
Autres capitaux propres ¦ 1,002,132 ¦ 1,019,435 ¦ -17,303
Résultat net de l'exercice ¦ 2,057,169 ¦ 2,767,253 ¦ -710,084 ¦ Résultat financier ¦ 351,549 ¦ -288,420 ¦ 639,969
Dettes financières ¦ 6,889,515 ¦ 8,239,467 ¦ -1,349,952 ¦ Résultat des activités ordinaires ¦ 4,178,765 ¦ 4,542,145 ¦ -363,380
Dettes d'exploitation ¦ 32,567,386 ¦ 27,058,438 ¦ 5,508,948 ¦ Résultat H A O ¦ -114,142 ¦ 16,530 ¦ -130,672
trésorerie passif ¦ 390,357 ¦ 10,471 ¦ 379,886 ¦ Impôt sur le résultat ¦ 2,007,454 ¦ 1,791,422 ¦ 216,032
TOTAL PASSIF ¦ 59,844,464 ¦ 54,840,039 ¦ 5,004,425 ¦ Résultat net ¦ 2,057,169 ¦ 2,767,253 ¦ -710,084"""
    res, why = parse_statement("Etats financiers provisoires - BOLLORE TRANSPORT & LOGISTICS CI - Exercice 2005 (SAGA)", text)
    assert res, why
    assert round(res["current"]["total_assets"]) == 59844 and round(res["current"]["equity"]) == 19997, res["current"]
    assert round(res["previous"]["total_assets"]) == 54840 and round(res["previous"]["equity"]) == 19532, res["previous"]


def test_ocr_statement_with_stray_bars_and_lost_minus_sign():
    """Vivo Energy 2020 (scan relu par OCR « tableau ») : barres et « ] » collés aux nombres, « Passit Circulant », résultat net du compte
    de résultat sans son signe moins : la perte est reprise du bilan."""
    text = """Au capital de 3.150.000.000 F CFA
ETATS FINANCIERS PROVISOIRES NON AUDITES AU 31/12/2020 (en FCFA)
2- BILAN
Exercice 2019
Charges immobilisées ¦ 0] ¦ O|Capital social ¦ 3 150 000 000! ¦ 3 150 000 000
Immobilisations incorporelles ¦ 5 289 688 306| ¦ 5 226 091 890/Primes & réserves ¦ 9 432 000 000] ¦ 9 432 000 000
Immobilisations corporelles ¦ 38 159 511511] ¦ 35 907 656 973|Report à Nouveau ¦ 10 731 017 005] ¦ 9 765 550 830
Immobilisations financières ¦ 11 732 328 619/ Autres capitaux propres
| Résultat de l'exercice ¦ -4 857 695 794] 5 465 466 175
Stocks ¦ 5 306 454948] ¦ 6 526 724 448|Dettes financières et ressources assimilées ¦ 13 101 454 399] ¦ 12 372 932 919
Créances & emplois assimilés ¦ 13 425 076 670] ¦ 32 714 289 108/Passit Circulant ¦ 24 040 768 988] ¦ 43 668 583 053
Trésorerie Actif ¦ 4 281 411 311|Trésorerie Passif ¦ 18 498 125 001| ¦ 11 833 592 550
TOTAL ACTIF ¦ 74 596 026 622] ¦ 96 388 502 349| TOTAL PASSIF ¦ 74 596 026 622| ¦ 96 388 502 349
RESULTAT NET ¦ 4 857 695 794| ¦ 5 465 466 175"""
    res, why = parse_statement("VIVO ENERGY COTE D'IVOIRE : Etats Financiers - Exercice 2020", text)
    assert res, why
    assert round(res["current"]["total_assets"]) == 74596 and round(res["current"]["equity"]) == 18455, res["current"]
    assert res["current"]["net_income"] < 0 and any("signe repris du bilan" in w for w in res["warnings"])


def test_two_column_bilan_cie_with_provisions():
    """CIE 2015 : les provisions pour risques sont un poste du passif distinct des capitaux propres."""
    text = "\n".join([
        "BILAN AU 31 DECEMBRE 2015 (en milliers de francs CFA)",
        "Actif (net) ¦ Exercice 2015 ¦ Exercice 2014 ¦ Passif ¦ Exercice 2015 ¦ Exercice 2014",
        "Immobilisations incorporelles ¦ 5 096 337 ¦ 3 894 133 Capital ¦ 14 000 000 ¦ 14 000 000",
        "Immobilisations corporelles ¦ 50 817 224 ¦ 47 327 060 Primes et réserves ¦ 2 802 140 ¦ 2 805 654",
        "Avances et acomptes sur immobilisations ¦ 557 253 ¦ 238 410 Résultat de l'exercice ¦ 8 219 879 ¦ 8 277 486",
        "Immobilisations financières ¦ 1 098 235 ¦ 1 087 536 Dettes financières ¦ 46 438 740 ¦ 33 122 172",
        "Stocks ¦ 30 113 684 ¦ 26 044 601 Provision pour risques et charges ¦ 9 191 919 ¦ 8 274 567",
        "Créances et emplois assimilés ¦ 732 974 001 ¦ 575 479 212 Passif circulant ¦ 759 341 071 ¦ 595 246 883",
        "Trésorerie actif ¦ 28 188 762 ¦ 10 099 873 Trésorerie passif ¦ 8 851 747 ¦ 2 444 063",
        "Total actif ¦ 848 845 496 ¦ 664 170 825 Total passif ¦ 848 845 496 ¦ 664 170 825"])
    res, why = parse_statement("Etats financiers provisoires - CIE CI - Exercice 2015", text)
    assert res, why
    assert round(res["current"]["equity"]) == 25022 and round(res["previous"]["equity"]) == 25083, (res["current"], res["previous"])


def _row(t, y, ta, eq, ni=None, scope="social"):
    d = {"total_assets": ta, "equity": eq}
    if ni is not None:
        d["net_income"] = ni
    return {"ticker": t, "year": y, "scope": scope, "data": d}


def test_continuity_keeps_real_recapitalisation_and_drops_isolated_break():
    from app.pipeline.balance_sheets import validate_continuity
    # SMBC : 2017 = 2016 + résultat 2017 -> enchaînement cohérent, on garde tout
    ok, _ = validate_continuity([_row("SMBC.CI", 2016, 83_466, 175, 6_860), _row("SMBC.CI", 2017, 89_804, 7_680, 7_506)])
    assert len(ok) == 2
    # dernière année avec résultat net connu : rupture conservée (dividende exceptionnel possible, FTSC)
    ok, _ = validate_continuity([_row("FTSC.CI", 2024, 61_062, 43_454, 18_595), _row("FTSC.CI", 2025, 39_149, 15_703, 466)])
    assert len(ok) == 2
    # dernière année SANS résultat net et capitaux propres qui s'effondrent : écartée (STBC)
    ok, sk = validate_continuity([_row("STBC.CI", 2021, 37_826, 16_607, 9_642), _row("STBC.CI", 2022, 31_612, -8_618)])
    assert [r["year"] for r in ok] == [2021] and sk


def test_continuity_next_year_confirms_a_step_change():
    from app.pipeline.balance_sheets import validate_continuity
    rows = [_row("UNLC.CI", 2021, 48_697, 1_700, 6_091), _row("UNLC.CI", 2022, 24_484, -11_299, -6_908), _row("UNLC.CI", 2023, 23_010, -10_659, 640)]
    ok, _ = validate_continuity(rows)
    assert len(ok) == 3


def test_continuity_drops_same_figures_twice_and_isolated_total_assets_spike():
    from app.pipeline.balance_sheets import validate_continuity
    twin = [_row("BOAN.NE", 2012, 192_791.2, 21_301.4, 3_865.1), _row("BOAN.NE", 2013, 187_871, 17_986, 3_144), _row("BOAN.NE", 2014, 192_790.8, 21_300.9, 3_865)]
    ok, _ = validate_continuity(twin)
    assert [r["year"] for r in ok] == [2013]
    spike = [_row("SEMC.CI", 2006, 17_940, 6_890, 1_634), _row("SEMC.CI", 2008, 48_691, 5_054), _row("SEMC.CI", 2009, 18_448, 4_998, 4_236)]
    ok, _ = validate_continuity(spike)
    assert [r["year"] for r in ok] == [2006, 2009]
    # niveau qui change durablement (une seule côté) : conservé (CFAC 2012)
    step = [_row("CFAC.CI", 2010, 13_860, 8_181), _row("CFAC.CI", 2011, 17_539, 7_317, 357), _row("CFAC.CI", 2012, 46_972, 20_391, 3_592)]
    ok, _ = validate_continuity(step)
    assert len(ok) == 3


def test_continuity_ignores_other_scope():
    from app.pipeline.balance_sheets import validate_continuity
    rows = [_row("ABJC.CI", 2023, 12_884, 5_167, 1_358), _row("ABJC.CI", 2024, 9_760, 4_182, scope="consolide")]
    ok, _ = validate_continuity(rows)
    assert len(ok) == 2


def test_continuity_drops_equity_copied_from_previous_year():
    """SOGC 2010 : mêmes capitaux propres que 2009 (43 182) alors que le total actif a changé de 13 % -> colonne relue, exercice écarté."""
    from app.pipeline.balance_sheets import validate_continuity
    ok, sk = validate_continuity([_row("SOGC.CI", 2009, 63_615, 43_182), _row("SOGC.CI", 2010, 71_793, 43_182)])
    assert [r["year"] for r in ok] == [2009] and sk


def test_statements_of_another_entity_in_title_are_ignored():
    """« … Exercice 2011 (SARI CI) » : états d'une filiale de CFAO Motors CI, pas de la société cotée ; « (Shell CI) » est l'ancien nom de Vivo."""
    text = "\n".join(["BILAN AU 31 DECEMBRE 2011 (en milliers de francs CFA)",
                      "Capital ¦ 1 000 ¦ 1 000", "Total actif ¦ 5 000 ¦ 4 000", "Total passif ¦ 5 000 ¦ 4 000"])
    res, why = parse_statement("Etats financiers provisoires - CFAO MOTORS CI - Exercice 2011 (SARI CI)", text)
    assert res is None and "filiale" in why


def test_manual_exclusions_are_applied(db):
    """BOAN 2020 et 2021 : capitaux propres reconnus faux à la main, l'exercice n'entre pas dans la table même si le lecteur le lit."""
    from app.pipeline import balance_sheets as bs
    assert ("BOAN.NE", 2020) in bs.MANUAL_EXCLUSIONS and ("BOAN.NE", 2021) in bs.MANUAL_EXCLUSIONS


def test_manual_statements_balance():
    """ONATEL (Moov Africa Burkina) 2019-2020 saisis depuis le PDF : capitaux propres = somme des postes, passif bouclé sur le total actif."""
    from app.pipeline.balance_sheets import MANUAL_STATEMENTS
    for m in MANUAL_STATEMENTS:
        d = m["data"]
        assert d["total_assets"] > d["equity"] > 0
    y20 = next(m["data"] for m in MANUAL_STATEMENTS if m["year"] == 2020)
    assert round(34_000 + 0.414495 + 6_800 + 31_051.547884, 3) == round(y20["equity"], 3)
    # passif : capitaux propres + dettes financières (DD) + passif circulant (DP) + trésorerie passif (DT) + écart de conversion (DV)
    assert abs(y20["equity"] + y20["financial_debt"] + 77_383.420415 + y20["cash_liabilities"] + 2.598758 - y20["total_assets"]) < 0.001
