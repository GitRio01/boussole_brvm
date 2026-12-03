from datetime import date

from app.collectors.esv_dividendes import cle_depuis_pdf, date_fr, parse_esv, parse_richbourse

ESV_HTML = """<table><tr><th>Emetteur</th><th>Obligation</th><th>Action</th><th>Exercice comptable</th><th>Date de paiement</th><th>Date ex-dividende</th><th>Montant du dividende net</th><th>Avis</th></tr>
<tr><td>SMB</td><td></td><td></td><td>2025</td><td>18 septembre 2026</td><td>17 septembre 2026</td><td>800 FCFA</td><td><a href="/sites/default/files/20260904_-_avis_ndeg261_brvmdg_-_paiement_de_dividendes_exercice_2025_-_smb_ci.pdf">Télécharger</a></td></tr>
<tr><td>SGCI</td><td></td><td></td><td>2025</td><td>24 août 2026</td><td>21 août 2026</td><td>2 606 FCFA</td><td><a href="/x/20260806_-_avis_-_paiement_de_dividendes_exercice_2025_-_societe_generale_ci.pdf">Télécharger</a></td></tr>
<tr><td>TOTAL</td><td></td><td></td><td>2025</td><td>31 août 2026</td><td>28 août 2026</td><td>158,8270 FCFA</td><td><a href="/x/a_-_totalenergies_marketing_ci.pdf">T</a></td></tr></table>"""
RB_HTML = """<table><tr><th>#</th><th>Société</th><th>Dividende net, FCFA par action</th><th>Rendement</th><th>Détachement (ex-dividende)</th><th>Paiement (mise en paiement)</th><th>Statut</th></tr>
<tr><td>1</td><td>BOLLORE - AGL (SDSC)</td><td>92</td><td>3,34 %</td><td>26 oct.</td><td>27 oct.</td><td>Versé</td></tr></table>"""


def test_parse_esv_colonnes_par_intitule():
    r = parse_esv(ESV_HTML)
    assert [x["montant"] for x in r] == [800, 2606, 158.827]
    assert r[0]["ticker"] == "SMBC.CI" and r[0]["paiement"] == date(2026, 9, 18) and r[0]["detachement"] == date(2026, 9, 17) and r[0]["exercice"] == 2025
    assert r[1]["ticker"] == "SGBC.CI" and r[2]["ticker"] == "TTLC.CI"


def test_cle_et_dates():
    assert cle_depuis_pdf("https://x/y_-_exo_2025_-_nei-ceda_ci.pdf") == "NEI CEDA CI"
    assert date_fr("26 oct.", 2026) == date(2026, 10, 26) and date_fr("1er mars 2024") == date(2024, 3, 1) and date_fr("n'importe quoi") is None


def test_parse_richbourse():
    r = parse_richbourse(RB_HTML, 2026)[0]
    assert (r["code"], r["net"], r["exercice"], r["paiement"], r["statut"]) == ("SDSC", 92, 2025, date(2026, 10, 27), "Versé")


def test_nature_montant_brut_ou_net():
    from scripts.extraire_dividendes import nature_montant

    assert nature_montant("SMBC.CI", 2025, 800, 704) == "brut"     # 800 × 0,88 = 704 (net Sika)
    assert nature_montant("SDSC.CI", 2025, 92, 92) == "net"        # égal à la référence nette
    assert nature_montant("XXXX.CI", 2025, 500, None) == "brut"


def test_ticker_esv_emetteur_prioritaire_et_conflit():
    from app.collectors.esv_dividendes import ticker_esv

    assert ticker_esv("BANK OF AFRICA NG", "BOAN") == "BOAN.NE"
    assert ticker_esv("BOLLORE TRANSPORT & LOGISTICS", "AVIS N 163 2020 DCBR DG DIVIDENDE EXERCICE 2019 BOLLORE TRANSPORT LOGISTICS CI") == "SDSC.CI"
    assert ticker_esv("", "CBI BF") == "CBIBF.BF"
    assert ticker_esv("SODECI", "SUCRIVOIRE CI") is None          # étiquettes contradictoires : on ne devine pas
    assert ticker_esv("AIR LIQUIDE CI", "AIR LIQUIDE CI") is None


def test_dividend_map_prefere_le_net_des_documents_quand_sika_donne_le_brut():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.database import Base
    from app.models import Dividend, PaidDividend
    from app.routers.fundamentals import dividend_map

    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    with Session(eng) as db:
        db.add_all([Dividend(key="a", company="Sonatel", ticker="SNTS.SN", year=2021, amount=140.0),       # = brut 1400 / 10
                    Dividend(key="b", company="Sonatel", ticker="SNTS.SN", year=2022, amount=135.0),       # net réel : on n'y touche pas
                    PaidDividend(key="SNTS.SN|2021", ticker="SNTS.SN", year=2021, net_per_share=126.0, gross_per_share=140.0, source="esv"),
                    PaidDividend(key="SNTS.SN|2022", ticker="SNTS.SN", year=2022, net_per_share=135.0, gross_per_share=150.0, source="esv")])
        db.commit()
        m = dividend_map(db)
    assert m["SNTS.SN"][2021] == 126.0 and m["SNTS.SN"][2022] == 135.0
