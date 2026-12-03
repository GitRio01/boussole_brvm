from datetime import datetime

from scripts.planificateur import Etat, taches_dues


def d(j, h, m=0):          # 2026-12-02 = mercredi
    return datetime(2026, 12, j, h, m)


def test_direct_demarre_a_0855_et_pas_avant():
    assert taches_dues(d(2, 8, 54), Etat(), False) == []
    assert taches_dues(d(2, 8, 55), Etat(), False) == ["live"]
    assert taches_dues(d(2, 12), Etat(), False) == ["live"]            # PC allumé en cours de séance : lancé tout de suite


def test_pas_de_double_lancement_et_relance_limitee():
    e = Etat(live_jour=d(2, 9).date(), live_relances=0)
    assert taches_dues(d(2, 10), e, True) == []                        # déjà en cours
    assert taches_dues(d(2, 10), e, False) == ["live"]                 # arrêté trop tôt : relance
    e.live_relances = 5
    assert taches_dues(d(2, 10), e, False) == []
    assert taches_dues(d(2, 15, 31), Etat(), False) == []              # séance terminée


def test_collecte_du_soir_une_fois_par_jour():
    assert taches_dues(d(2, 16, 59), Etat(), False) == []
    assert taches_dues(d(2, 17), Etat(), False) == ["soir"]
    assert taches_dues(d(2, 17, 5), Etat(soir_jour=d(2, 17).date()), False) == []
    assert taches_dues(d(2, 23, 30), Etat(), False) == []              # trop tard pour rattraper


def test_week_end_rien():
    assert taches_dues(d(5, 10), Etat(), False) == [] and taches_dues(d(6, 17), Etat(), False) == []
