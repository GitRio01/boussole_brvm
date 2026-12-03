from app.collectors.logos import acronyme, sigles, trouver_entite, extension, meilleur, normaliser, parse_annuaire, pays_depuis, slug

HTML = '''<div class="views-row"><div class="views-field"><span class="field-content">
<div class="title"><img class="img-responsive" src="https://www.brvm.org/sites/default/files/styles/flag/public/ivoire_25.png?itok=a" alt=""> AFRICA GLOBAL LOGISTICS (AGL) CÔTE D'IVOIRE </div>
<div class="bloc_country"><div class="visuel_sgi"><a href="/fr/emetteurs/societes-cotees/agl-ci"><img src="https://www.brvm.org/sites/default/files/styles/logo_intervenant/public/aglci.jpg?itok=h" alt=""></a></div>
<div class="adresse_sgi">Avenue Christiani - Treichville</div><div class="bp">1727 ABIDJAN 01, CÔTE D'IVOIRE</div><div class="tel_sgi">(225) 27 21 22 04 20</div><div class="site_sgi"></div></div></span></div></div>
<div class="views-row"><span class="field-content"><div class="Sénégal"><img src="https://www.brvm.org/sites/default/files/styles/flag/public/senegal_13.png?itok=r"> ABCO Bourse</div>
<div class="bloc_country"><div class="visuel_sgi"><img src="https://www.brvm.org/sites/default/files/styles/logo_intervenant/public/abco_0.png?itok=q"></div>
<div class="site_sgi">www.abcobourse.com </div></div></span></div>
<div class="views-row"><span class="field-content"><div class="title">Sans logo SA</div></span></div>'''


def test_parse_annuaire():
    r = parse_annuaire(HTML, "https://www.brvm.org/fr/emetteurs/societes-cotees")
    assert [x["nom"] for x in r] == ["AFRICA GLOBAL LOGISTICS (AGL) CÔTE D'IVOIRE", "ABCO Bourse", "Sans logo SA"]
    assert r[0]["pays_code"] == "CI" and r[0]["logo_url"].endswith("/logo_intervenant/public/aglci.jpg")
    assert r[0]["page"].endswith("/agl-ci") and r[0]["adresse"].startswith("Avenue Christiani")
    assert r[1]["pays_code"] == "SN" and r[1]["site"] == "www.abcobourse.com" and r[1]["logo_url"].endswith("abco_0.png")
    assert r[2]["logo_url"] is None and r[2]["pays_code"] is None


def test_pays_slug_extension():
    assert pays_depuis("guinee-bissau_2.png")[0] == "GW" and pays_depuis("x", "DAKAR - SENEGAL")[0] == "SN"
    assert pays_depuis("burkina_0.png")[1] == "Burkina Faso" and pays_depuis("autre.png") == (None, None)
    assert slug("SOCIÉTÉ Générale (CI) & Co") == "societe-generale-ci-co"
    assert extension("https://x/a/b.JPG") == "jpg" and extension("https://x/a/b") == "png"


def test_rapprochement_filtre_par_pays():
    cands = [{"nom": "BANK OF AFRICA BURKINA FASO", "pays_code": "BF"}, {"nom": "BANK OF AFRICA CÔTE D'IVOIRE", "pays_code": "CI"},
             {"nom": "SONATEL SA", "pays_code": "SN"}]
    e, s = meilleur("Bank of Africa Côte d'Ivoire", cands, "CI")
    assert e["pays_code"] == "CI" and s > 0.9
    e, s = meilleur("Sonatel", cands, "CI")           # même nom mais pays différent : pas de faux rapprochement
    assert e is None or s < 0.72
    assert normaliser("Société Générale S.A.") == "generale"


def test_acronyme_et_rapprochement_sgi():
    assert acronyme("Société Burkinabè d'Intermédiation Financière") == "sbif" and acronyme("Orange Côte d'Ivoire") == "oci"
    e, s = meilleur("Société Burkinabè d'Intermédiation Financière (SBIF)", [{"nom": "SGI SBIF", "pays_code": "BF"}, {"nom": "SGI TOGO S.A", "pays_code": "TG"}], "BF")
    assert e["nom"] == "SGI SBIF" and s >= 0.72


def test_sigle_entre_parentheses_et_surcharge_par_nom():
    e, s = meilleur("SBIF (Société Burkinabè d'Intermédiation Financière)", [{"nom": "SGI SBIF", "pays_code": "BF"}], "BF")
    assert e and s >= 0.72 and "sbif" in sigles("SBIF (Société Burkinabè d'Intermédiation Financière)")
    ent = [{"id": "c/a", "nom": "TOTAL Côte d'Ivoire (TOTAL Côte d’Ivoire)"}, {"id": "c/b", "nom": "TOTAL Sénégal"}, {"id": "c/c", "nom": "Bank of Africa Sénégal"}]
    assert trouver_entite("total senegal", ent)["id"] == "c/b" and trouver_entite("total", ent) is None
    assert trouver_entite("c/a", ent)["id"] == "c/a" and trouver_entite("inconnu", ent) is None
