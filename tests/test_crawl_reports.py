from scripts.crawl_brvm_reports import classer, slugs_societes


def test_classement_des_titres():
    assert classer("ONATEL : Etats financiers approuvés exercice 2020") == "etats"
    assert classer("SOGB - Rapport annuel 2023") == "rapport_annuel"
    assert classer("Activités du 1er semestre 2024") == "semestriel"
    assert classer("Convocation à l'Assemblée Générale") == "ag"
    assert classer("SIB CI : Rapport d'activités - 1er semestre 2024") == "semestriel"
    assert classer("ETI TG : Rapport d'activités - 3e trimestre 2026") == "trimestriel"
    assert classer("SMB : Rapports Annuels Exercice 2020") == "rapport_annuel"
    assert classer("ERIUM CI : Attestation des Commissaires Aux Comptes sur le Rapport d'activités - 1er semestre") == "commissaires"
    assert classer("ONATEL SA : Communiqué - Résultats financier exercice 2020") == "communique"
    assert classer("Document sans mot-clé") == "autre"


def test_slugs_dedoublonnes():
    html = ('<a href="/fr/rapports-societe-cotes/bbgci">x</a><a href="/fr/rapports-societe-cotes/bbgci?page=1">y</a>'
            '<a href="https://www.brvm.org/fr/rapports-societe-cotes/air-liquide-ci">z</a><a href="/autre">w</a>')
    assert slugs_societes(html) == ["bbgci", "air-liquide-ci"]
