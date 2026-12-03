from collections import Counter

from sqlalchemy import select

from app.models import Document, Instrument, NewsArticle, TextMention
from app.nlp import companies
from app.pipeline.linking import link_all


def test_find_mentions_company_and_code():
    m = companies.find_mentions("Sonatel (SNTS) publie ses résultats ; Orange Côte d'Ivoire suit.")
    assert m["SNTS"] == 2 and m["ORAC"] == 1


def test_generic_group_names_are_not_linked():
    assert not companies.find_mentions("Le groupe Orange, Total et Bank of Africa annoncent... Société Générale aussi.")


def test_subsidiary_names_distinguished():
    m = companies.find_mentions("BOA Sénégal et Bank of Africa Mali")
    assert m["BOAS"] == 1 and m["BOAM"] == 1 and sum(m.values()) == 2


def test_accents_and_case_ignored():
    assert companies.find_mentions("NESTLE COTE D'IVOIRE")["NTLC"] == 1
    assert companies.find_mentions("nestlé côte d’ivoire")["NTLC"] == 1


def test_lowercase_code_not_matched():
    assert not companies.find_mentions("la sogc est loin")        # code reconnu seulement en majuscules


def test_truncated_sika_company_names():
    assert companies.company_to_code("BANK OF AFRICA SENEG") == "BOAS"
    assert companies.company_to_code("BANK OF AFRICA") is None             # groupe : ambigu
    assert companies.company_to_code("SOCIETE IVOIRIENNE D") is None       # SIB ou SITAB : ambigu


def test_dominant_requires_clear_winner():
    assert companies.dominant(Counter({"SNTS": 3})) == "SNTS"
    assert companies.dominant(Counter({"SNTS": 2, "ORAC": 2})) is None
    assert companies.dominant(Counter({"SNTS": 2, "ORAC": 2}), {"ORAC"}) == "ORAC"   # titre = bonus


def test_aliases_unique_across_tickers():
    seen: dict[str, str] = {}
    for code, aliases in {**companies.COMPANIES, **companies.INDICES}.items():
        for a in aliases:
            n = companies.normalize(a)
            assert seen.setdefault(n, code) == code, f"alias ambigu : {a}"


def test_link_all_idempotent(db):
    db.add_all([Instrument(ticker="SNTS.sn", code="SNTS", country="SN", name="Sonatel"),
                Instrument(ticker="ORAC.ci", code="ORAC", country="CI", name="Orange CI")])
    db.add_all([
        NewsArticle(source="s", url="u1", content_hash="h1", title="Sonatel relève son dividende", content="Sonatel ..."),
        NewsArticle(source="s", url="u2", content_hash="h2", title="Marché régional", content="Rien de coté."),
        NewsArticle(source="s", url="u3", content_hash="h3", title="Duel", content="Sonatel et Orange Côte d'Ivoire"),
        Document(source="sika", doc_type="communique", url="d1", title="Résultats", company="ORANGE CI", text=""),
        Document(source="brvm", doc_type="avis", url="d2", title="Avis", text="BOA Sénégal"),   # BOAS pas en base
    ])
    db.commit()
    st = link_all(db)
    assert st["articles"] == 3 and st["articles_lies"] == 1 and st["documents_lies"] == 1
    tick = {a.url: a.ticker for a in db.scalars(select(NewsArticle))}
    assert tick == {"u1": "SNTS.sn", "u2": None, "u3": None}
    assert db.scalar(select(Document.ticker).where(Document.url == "d1")) == "ORAC.ci"
    n1 = len(db.scalars(select(TextMention)).all())
    link_all(db)
    assert len(db.scalars(select(TextMention)).all()) == n1                 # pas de doublons
    both = db.scalars(select(TextMention).where(TextMention.kind == "article")).all()
    assert {m.ticker for m in both} == {"SNTS.sn", "ORAC.ci"} and n1 == 4


def test_bicb_real_brvm_name():
    assert companies.find_mentions("BANQUE INTERNATIONALE POUR LE COMMERCE DU BENIN : BIIC BN Rapport")["BICB"] >= 1


def test_only_new_skips_already_linked_and_picks_up_new(db):
    db.add(Instrument(ticker="SNTS.sn", code="SNTS", country="SN", name="Sonatel"))
    db.add(NewsArticle(source="s", url="a1", content_hash="h1", title="Sonatel annonce", content="Sonatel"))
    db.commit()
    first = link_all(db, only_new=True)
    assert first["articles"] == 1 and first["articles_lies"] == 1
    assert link_all(db, only_new=True)["articles"] == 0                    # rien de nouveau : déjà lié
    db.add(NewsArticle(source="s", url="a2", content_hash="h2", title="Sonatel recrute", content="Sonatel"))
    db.commit()
    assert link_all(db, only_new=True)["articles"] == 1                    # seul le nouvel article est traité


def test_pipeline_link_step(db):
    from app.collectors import pipeline
    db.add(Instrument(ticker="SNTS.sn", code="SNTS", country="SN", name="Sonatel"))
    db.add(NewsArticle(source="s", url="a1", content_hash="h1", title="Sonatel annonce", content="Sonatel"))
    db.commit()
    assert "link" in pipeline.STEPS
    res = pipeline.run_steps(db, ["link"], fetcher=object())[0]
    assert res["status"] == "ok" and res["n"] == 1 and "1 rattachés" in res["message"].replace("+ 0 ", "")
    dry = pipeline.run_steps(db, ["link"], dry_run=True, fetcher=object())[0]
    assert dry["n"] == 0
