from datetime import date

import pytest

from app.nlp.dividendes import meilleur_par_exercice, nombre_fr, parse_calendrier, parse_resolution, ticker_calendrier

CAL = ("CALENDRIER DE PAIEMENT DES DIVIDENDES Siège social : 18, Rue Joseph Anoma -01 BP 3802 Abidjan 01 Titres Montant du dividende net par action en FCFA "
       "Numéro de l'Avis Date de publication de l'Avis au BOC Ex-dividende Date de paiement du dividende T-2 T BOA BF 428 070-2025 BRVMDG 07/04/2025 17/04/2025 22/04/2025 "
       "BOA CI 469 092-2025 BRVMDG 05/05/2025 16/05/2025 20/05/2025 SONATEL SN 1 655 082-2025 BRVMDG 18/04/2025 20/05/2025 22/05/2025 "
       "02 septembre 2025 ANNEE : 2025 CALENDRIER DE PAIEMENT DES DIVIDENDES Siège social : 18, Rue Joseph Anoma -01 BP 3802 Abidjan 01 "
       "TOTALENERGIES MARKETING CI 222,3578 (*) 205-2025 BRVMDG 20/08/2025 01/09/2025 03/09/2025 PALM CI 513,012 (*) 209-2025 BRVMDG 25/08/2025 08/09/2025 10/09/2025 "
       "BIIC BN 254,6 212-2025 BRVMDG 28/08/2025 11/09/2025 15/09/2025 (*) Dividende brut ; IRVM applicable de 12 %")


def test_nombres_francais():
    assert nombre_fr("4.500") == 4500 and nombre_fr("185,71") == 185.71 and nombre_fr("1 655") == 1655 and nombre_fr("0,9184") == 0.9184
    assert nombre_fr("1.361") == 1361 and nombre_fr("476,0904") == 476.0904 and nombre_fr("abc") is None and nombre_fr("12 34") is None


def test_calendrier_lignes_et_dates():
    r = {x["cle"]: x for x in parse_calendrier(CAL, 2024)}
    assert len(r) == 6
    assert r["SONATEL SN"]["montant"] == 1655 and r["SONATEL SN"]["type_montant"] == "net" and r["SONATEL SN"]["avis"] == "082-2025"
    assert r["SONATEL SN"]["detachement"] == date(2025, 5, 20) and r["SONATEL SN"]["paiement"] == date(2025, 5, 22)
    assert r["BOA BF"]["montant"] == 428 and r["TOTALENERGIES MARKETING CI"]["type_montant"] == "brut" and r["TOTALENERGIES MARKETING CI"]["montant"] == 222.3578
    assert r["BIIC BN"]["montant"] == 254.6
    assert ticker_calendrier("sonatel sn") == "SNTS.SN" and ticker_calendrier("BOA BN") == "BOAB.BJ" and ticker_calendrier("INCONNU CI") is None


@pytest.mark.parametrize("texte,brut,net,exo,pay", [
    ("Ainsi, chacune des 56 000 000 actions formant le capital, recevra un dividende brut de 185,71 FCFA. Le dividende sera mis en paiement à compter du 1er juillet 2021", 185.71, None, None, date(2021, 7, 1)),
    ("Elle fixe le dividende brut unitaire à 4.500 F.CFA pour chacune des 1.646.084 actions, correspondant à un dividende net de 4.050 F.CFA", 4500, 4050, None, None),
    ("fixe à 1.361 F CFA le dividende brut revenant à chaque action. le dividende net de 1.225 F CFA par action sera mis", 1361, 1225, None, None),
    ("l'exercice clos le 31 décembre 2020 ... dividende brut unitaire de 459 F CFA ... dividende net correspondant à une rémunération de 436 F CFA par action de 1 000 F CFA. Le paiement s'effectuera à partir du 20 mai 2021", 459, 436, 2020, date(2021, 5, 20)),
    ("le montant du dividende annuel effectif au titre de l'exercice 2025 s'élève à 229 FCFA par action (IRVM)", 229, None, 2025, None),
])
def test_resolutions(texte, brut, net, exo, pay):
    r = parse_resolution(texte)
    assert r["brut"] == brut and r["net"] == net and r["exercice"] == exo and r["paiement"] == pay


def test_pas_de_distribution_et_ordre_du_jour_seul():
    assert parse_resolution("Distribution de dividendes : pas de distribution de dividendes")["aucun"] is True
    assert parse_resolution("5. Distribution des dividendes 6. Quitus aux Administrateurs") is None
    assert parse_resolution("Dividendes ... report", date(2023, 6, 2)) is None


def test_exercice_par_defaut_et_source_la_plus_fiable():
    assert parse_resolution("dividende brut de 100 FCFA", date(2023, 6, 2))["exercice"] == 2022
    lignes = [{"ticker": "AAA.CI", "exercice": 2023, "brut": 100.0, "net": None, "source": "ag"},
              {"ticker": "AAA.CI", "exercice": 2023, "brut": 95.0, "net": 85.0, "source": "calendrier"},
              {"ticker": "AAA.CI", "exercice": 2023, "brut": 100.0, "net": None, "source": "ag"}]
    m = meilleur_par_exercice(lignes)[("AAA.CI", 2023)]
    assert m["source"] == "calendrier" and m["brut"] == 95.0


def test_garde_fous():
    assert parse_resolution("dividende brut de 3.199.747.046 FCFA", date(2024, 6, 1)) is None
    assert parse_resolution("exercice 2026 dividende brut de 100 FCFA", date(2021, 6, 4))["exercice"] == 2020
    assert ticker_calendrier("TRACTAFRIC MOTORS CI") == "PRSC.CI" and ticker_calendrier("SOCIETE GENERALE CI") == "SGBC.CI"


def test_facteurs_echelle():
    from app.nlp.dividendes import facteurs_echelle
    r = facteurs_echelle({2022: 10.0, 2023: 9.97, 2024: 10.0}, [2020, 2021, 2022, 2023, 2024, 2025])
    assert r[2022] == (10, "sika") and r[2021] == (10, "extrapole") and r[2025] == (10, "incertain")
    r = facteurs_echelle({2022: 2.0, 2023: 2.01, 2024: 1.0}, [2021, 2022, 2024, 2025])
    assert r[2021] == (2, "extrapole") and r[2024] == (1, "sika") and r[2025] == (1, "extrapole")
    assert facteurs_echelle({2023: 1.6}, [2023, 2024])[2023] == (None, "desaccord")
    assert facteurs_echelle({}, [2020])[2020] == (None, "non_verifiable")
    assert facteurs_echelle({2021: 5.0, 2024: 5.0}, [2022])[2022] == (5, "voisins")


def test_retenir_et_date_plausible():
    from app.nlp.dividendes import date_paiement_plausible, retenir
    base = dict(net_ajuste=166.0, statut_echelle="sika", ecart_apres=0.0, rendement_net_pct=4.5)
    assert retenir(base)[0]
    assert not retenir({**base, "statut_echelle": "desaccord"})[0] and not retenir({**base, "statut_echelle": "incertain"})[0]
    assert not retenir({**base, "ecart_apres": 0.2})[0] and not retenir({**base, "rendement_net_pct": 33.5})[0]
    assert not retenir({**base, "net_ajuste": float("nan")})[0] and not retenir({**base, "rendement_net_pct": None})[0]
    assert date_paiement_plausible(date(2025, 5, 22), 2024) == date(2025, 5, 22)
    assert date_paiement_plausible(date(2021, 5, 12), 2023) is None and date_paiement_plausible(None, 2023) is None
