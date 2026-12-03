"""États financiers PDF (documents de type etats_financiers) -> table bilans.

Pour chaque (titre, exercice) on garde le meilleur état disponible : la colonne « exercice courant » d'un état de cet
exercice l'emporte sur la colonne N-1 d'un état plus récent ; à égalité, celui dont le résultat net colle à celui de
Sika Finance, puis « annule et remplace », puis « approuvés », puis le plus complet, puis le plus récent.
"""
from __future__ import annotations

import logging
from collections import Counter

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.collectors.financial_statements import FIELDS, TOTAL_ASSETS_RANGE_M, code_from_title, parse_statement
from app.models import BalanceSheet, Document, FinancialStatement, Instrument

log = logging.getLogger(__name__)
CHUNK = 10

# Exercices vérifiés à la main contre le PDF et reconnus faux : la lecture automatique y prend la mauvaise colonne ou un chiffre tronqué
# (« un ROE faux est pire qu'un ROE absent »). Ils sont écartés tant que le document n'est pas relu correctement.
MANUAL_EXCLUSIONS = {
    ("BOAN.NE", 2020): "capitaux propres 3 724 (chiffre tronqué dans le scan ; la banque tourne autour de 37-40 milliards)",
    ("BOAN.NE", 2021): "capitaux propres 35 826 = colonne 2019 du tableau d'évolution des résultats, pas 2021",
}

# Exercices saisis à la main depuis le PDF lui-même (scans que la lecture automatique ne sait pas exploiter). Montants en millions de FCFA,
# vérifiés : le passif boucle sur le total actif et les capitaux propres sont la somme de leurs postes. Ils remplacent toute lecture automatique.
_ONATEL_PDF = "fichier local data/raw/20210407_-_etats_financiers_exercice_2020_-_onatel.pdf (états provisoires certifiés, Moov Africa Burkina)"
MANUAL_STATEMENTS = [
    dict(ticker="ONTBF.BF", year=2020, framework="syscohada", scope="social", doc_url=_ONATEL_PDF,
         data=dict(total_assets=247_794.251510, equity=71_851.962379, financial_debt=81_911.191078, cash_assets=28_614.675841,
                   cash_liabilities=16_645.078880, net_income=31_051.547884)),
    dict(ticker="ONTBF.BF", year=2019, framework="syscohada", scope="social", doc_url=_ONATEL_PDF,
         data=dict(total_assets=261_563.615481, equity=70_889.054495, financial_debt=90_586.211736, cash_assets=20_764.340684,
                   cash_liabilities=17_039.428446, net_income=30_085.907977)),
]

# Lot 1 de lecture manuelle (30 premiers PDF de data/raw/plan_lecture.json) : états vérifiés visuellement, passif = total actif
# (et capitaux propres = somme des postes). Banques : seuls total actif, capitaux propres et résultat net sont saisis.
# « dettes financières » = total dettes financières et ressources assimilées (emprunts + location-acquisition + provisions financières).
MANUAL_STATEMENTS += [
    dict(ticker="BICC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240502_-_etats_financiers_-_exercice_2023_-_bici_ci.pdf",
         data=dict(total_assets=920_563.000000, equity=83_574.000000, net_income=16_694.000000)),
    dict(ticker="BOAB.BJ", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260415_-_etats_financiers_-_exercice_2025_-_boa_bn.pdf",
         data=dict(total_assets=964_662.725647, equity=117_506.988771, net_income=20_107.229743)),
    dict(ticker="BOAB.BJ", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260415_-_etats_financiers_-_exercice_2025_-_boa_bn.pdf",
         data=dict(total_assets=940_187.227041, equity=117_396.355692, net_income=19_647.175711)),
    dict(ticker="BOAB.BJ", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250422_-_etats_financiers_certifies_par_les_commissaires_aux_comptes_-_exercice_2024_-_boa_benin.pdf",
         data=dict(total_assets=906_823.805860, equity=112_817.609313, net_income=21_528.745870)),
    dict(ticker="BOABF.BF", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250416_-_etats_financiers_certifies_par_les_commissaires_aux_comptes_-_exercice_2024_-_boa_bf.pdf",
         data=dict(total_assets=1_079_053.439830, equity=129_272.440868, net_income=22_419.223685)),
    dict(ticker="BOABF.BF", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250416_-_etats_financiers_certifies_par_les_commissaires_aux_comptes_-_exercice_2024_-_boa_bf.pdf",
         data=dict(total_assets=1_098_275.937341, equity=125_144.468974, net_income=29_062.589535)),
    dict(ticker="BOABF.BF", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240301_-_etats_financiers_certifies_-_exercice_2023_-_boa_bf.pdf",
         data=dict(total_assets=1_163_299.866414, equity=110_589.308010, net_income=25_476.935672)),
    dict(ticker="BOAM.ML", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260324_-_etats_financiers_-_exercice_2025_-_boa_ml.pdf",
         data=dict(total_assets=593_455.000000, equity=49_820.000000, net_income=11_081.000000)),
    dict(ticker="BOAM.ML", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260324_-_etats_financiers_-_exercice_2025_-_boa_ml.pdf",
         data=dict(total_assets=541_491.000000, equity=46_194.000000, net_income=9_123.000000)),
    dict(ticker="BOAN.NE", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260401_-_rapport_des_commissaires_aux_comptes_sur_les_etats_financiers_annuels_-_exercice_2025_-_boa_ng.pdf",
         data=dict(total_assets=291_750.000000, equity=36_064.000000, net_income=409.000000)),
    dict(ticker="BOAN.NE", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260401_-_rapport_des_commissaires_aux_comptes_sur_les_etats_financiers_annuels_-_exercice_2025_-_boa_ng.pdf",
         data=dict(total_assets=322_404.000000, equity=42_156.000000, net_income=5_002.000000)),
    dict(ticker="BOAN.NE", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240325_-_etats_financiers_-_exercice_2023_-_boa_niger.pdf",
         data=dict(total_assets=349_869.246761, equity=45_669.476857, net_income=10_076.732131)),
    dict(ticker="BOAN.NE", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240325_-_etats_financiers_-_exercice_2023_-_boa_niger.pdf",
         data=dict(total_assets=357_508.751917, equity=44_172.691398, net_income=10_134.089251)),
    dict(ticker="BOAS.SN", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250319_-_etats_financiers_certifies_par_les_cacs_-_exercice_2024_-_boa_senegal.pdf",
         data=dict(total_assets=783_173.000000, equity=88_621.000000, net_income=19_984.000000)),
    dict(ticker="CABC.CI", year=2025, framework="ifrs", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.pdf",
         data=dict(total_assets=23_609.026000, equity=9_345.551000, financial_debt=417.601000, cash_assets=5_138.760000, cash_liabilities=0.000000, net_income=1_439.474000)),
    dict(ticker="CFAC.CI", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/etats_financiers_provisoire_exercice_2022_-_cfao_motors_ci_.pdf",
         data=dict(total_assets=86_632.701302, equity=17_133.122722, financial_debt=895.015766, cash_assets=13_704.007077, cash_liabilities=105.664122, net_income=5_533.563559)),
    dict(ticker="CFAC.CI", year=2021, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/etats_financiers_provisoire_exercice_2022_-_cfao_motors_ci_.pdf",
         data=dict(total_assets=66_380.321677, equity=25_619.459159, financial_debt=852.799325, cash_assets=13_326.922596, cash_liabilities=0.000000, net_income=6_710.916633)),
    dict(ticker="CIEC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240606_-_etats_financiers_-_exercice_2023_-_cie_ci.pdf",
         data=dict(total_assets=1_975_051.324890, equity=33_453.907540, financial_debt=70_319.774967, cash_assets=108_795.248525, cash_liabilities=87_350.722623, net_income=10_633.181710)),
    dict(ticker="LNBB.BJ", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250602_-_etats_financiers_-_exercice_2024_-_lnb_bn.pdf",
         data=dict(total_assets=40_645.921527, equity=33_417.094818, financial_debt=961.180819, cash_assets=19_188.755756, cash_liabilities=0.000000, net_income=3_913.886936)),
    dict(ticker="NEIC.CI", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260423_-_etats_financiers_syscohada_-_exercice_2025_-_nei_ceda_ci.pdf",
         data=dict(total_assets=7_472.668520, equity=5_754.898260, financial_debt=85.823448, cash_assets=4_195.612623, cash_liabilities=0.000000, net_income=2_036.626234)),
    dict(ticker="NEIC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260423_-_etats_financiers_syscohada_-_exercice_2025_-_nei_ceda_ci.pdf",
         data=dict(total_assets=6_675.647428, equity=3_718.272026, financial_debt=1_245.539586, cash_assets=4_761.519925, cash_liabilities=0.000000, net_income=-759.371358)),
    dict(ticker="NEIC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250613_-_etats_financiers_approuves_-_exercice_2024_-_nei-ceda_ci.pdf",
         data=dict(total_assets=9_058.172062, equity=5_637.643384, financial_debt=79.649522, cash_assets=5_399.629435, cash_liabilities=0.000000, net_income=1_167.140182)),
    dict(ticker="NTLC.CI", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260430_-_etats_financiers_-_exercice_2025_-_nestle_ci.pdf",
         data=dict(total_assets=189_958.727992, equity=29_588.107165, financial_debt=40_195.713982, cash_assets=9_296.074779, cash_liabilities=56_127.163151, net_income=18_426.899479)),
    dict(ticker="NTLC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250502_-_etats_financiers_-_exercice_2024_-_nestle_ci.pdf",
         data=dict(total_assets=177_852.053839, equity=29_258.935686, financial_debt=38_710.932387, cash_assets=2_622.927576, cash_liabilities=46_970.409239, net_income=18_149.967087)),
    dict(ticker="NTLC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250502_-_etats_financiers_-_exercice_2024_-_nestle_ci.pdf",
         data=dict(total_assets=170_340.779234, equity=27_661.768599, financial_debt=37_234.209479, cash_assets=4_385.663281, cash_liabilities=45_375.811260, net_income=16_556.698463)),
    dict(ticker="PALC.CI", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20230425_-_etats_financiers_exercice_2022_-_palm_ci.pdf",
         data=dict(total_assets=211_882.054214, equity=130_370.171479, financial_debt=10_611.776115, cash_assets=31_191.111484, cash_liabilities=0.000000, net_income=41_693.172115)),
    dict(ticker="PALC.CI", year=2021, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20230425_-_etats_financiers_exercice_2022_-_palm_ci.pdf",
         data=dict(total_assets=167_045.712552, equity=109_913.559311, financial_debt=17_237.902442, cash_assets=15_006.261643, cash_liabilities=2_445.363573, net_income=42_473.119895)),
    dict(ticker="PRSC.CI", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260430_-_etats_financiers_-_exercice_2025_-_tractafric_motors_ci.pdf",
         data=dict(total_assets=47_836.082683, equity=11_530.737895, financial_debt=1_927.244558, cash_assets=2_195.986066, cash_liabilities=6_287.553511, net_income=2_367.384402)),
    dict(ticker="PRSC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260430_-_etats_financiers_-_exercice_2025_-_tractafric_motors_ci.pdf",
         data=dict(total_assets=45_185.940196, equity=11_283.033493, financial_debt=1_886.828991, cash_assets=3_089.915672, cash_liabilities=2_540.834964, net_income=2_346.711607)),
    dict(ticker="SDSC.CI", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260803_-_etats_financiers_-_exercice_2025_-_africa_global_logistics_ci.pdf",
         data=dict(total_assets=259_448.240000, equity=73_551.806000, financial_debt=8_230.970000, cash_assets=76_781.848000, cash_liabilities=2_000.000000, net_income=784.970000)),
    dict(ticker="SDSC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250829_-_etats_financiers_et_rapport_des_cac_-_exercice_2024_-_africa_global_logistics_ci.pdf",
         data=dict(total_assets=188_126.016000, equity=77_808.003000, financial_debt=8_324.985000, cash_assets=21_202.541000, cash_liabilities=5_585.805000, net_income=21_068.974000)),
    dict(ticker="SDSC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250829_-_etats_financiers_et_rapport_des_cac_-_exercice_2024_-_africa_global_logistics_ci.pdf",
         data=dict(total_assets=157_733.319000, equity=61_747.077000, financial_debt=10_733.982000, cash_assets=15_236.248000, cash_liabilities=9_025.696000, net_income=17_138.527000)),
    dict(ticker="SEMC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20241216_-_etats_financiers_de_synthese_-exercice_2023_-_eviosys_packaging_siem_ci.pdf",
         data=dict(total_assets=30_745.259762, equity=13_049.120019, financial_debt=954.535852, cash_assets=3_352.316342, cash_liabilities=0.000000, net_income=1_012.055129)),
    dict(ticker="SEMC.CI", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20241216_-_etats_financiers_de_synthese_-exercice_2023_-_eviosys_packaging_siem_ci.pdf",
         data=dict(total_assets=32_641.610848, equity=12_037.064890, financial_debt=832.023535, cash_assets=3_270.637076, cash_liabilities=0.000000, net_income=3_857.786280)),
    dict(ticker="SHEC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250516_-_etats_financiers_2024_et_rapport_dactivites_du_1er_trimestre_2025_-_vivo_energy_ci.pdf",
         data=dict(total_assets=207_064.380555, equity=26_520.592002, financial_debt=10_444.665576, cash_assets=8_117.985271, cash_liabilities=56_673.546300, net_income=5_353.993378)),
    dict(ticker="SHEC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250516_-_etats_financiers_2024_et_rapport_dactivites_du_1er_trimestre_2025_-_vivo_energy_ci.pdf",
         data=dict(total_assets=168_468.608785, equity=25_678.578194, financial_debt=15_109.237353, cash_assets=3_043.361850, cash_liabilities=31_331.918348, net_income=4_011.602748)),
    dict(ticker="SOGC.CI", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260422_-_etats_financiers_syscohada_-_exercice_2025_-_sogb_ci.pdf",
         data=dict(total_assets=90_288.082000, equity=68_430.361000, financial_debt=5_221.799000, cash_assets=5_274.464000, cash_liabilities=699.537000, net_income=12_492.623000)),
    dict(ticker="SOGC.CI", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260422_-_etats_financiers_syscohada_-_exercice_2025_-_sogb_ci.pdf",
         data=dict(total_assets=88_962.049000, equity=68_898.842000, financial_debt=4_555.838000, cash_assets=2_096.844000, cash_liabilities=654.345000, net_income=13_110.790000)),
    dict(ticker="SOGC.CI", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20250616_-_etats_financiers_-_exercice_2024_-_sogb_ci.pdf",
         data=dict(total_assets=88_987.010000, equity=60_756.475000, financial_debt=9_599.021000, cash_assets=3_274.782000, cash_liabilities=730.690000, net_income=5_270.303000)),
    dict(ticker="SOGC.CI", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20230424_-_etats_financiers_exercice_2022_-_sogb_ci.pdf",
         data=dict(total_assets=93_857.925000, equity=68_879.313000, financial_debt=6_567.418000, cash_assets=3_545.518000, cash_liabilities=2_749.889000, net_income=15_652.984000)),
    dict(ticker="SOGC.CI", year=2021, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20230424_-_etats_financiers_exercice_2022_-_sogb_ci.pdf",
         data=dict(total_assets=97_008.610000, equity=66_230.636000, financial_debt=8_525.483000, cash_assets=1_341.178000, cash_liabilities=7_926.984000, net_income=14_728.280000)),
    dict(ticker="TTLS.SN", year=2025, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260430_-_etats_financiers_syscohada_-_exercice_2025_-_totalenergies_marketing_sn.pdf",
         data=dict(total_assets=158_397.943000, equity=20_718.610000, financial_debt=5_163.429000, cash_assets=20_567.268000, cash_liabilities=8_000.000000, net_income=6_146.527000)),
    dict(ticker="TTLS.SN", year=2024, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20260430_-_etats_financiers_syscohada_-_exercice_2025_-_totalenergies_marketing_sn.pdf",
         data=dict(total_assets=201_307.697000, equity=22_262.894000, financial_debt=5_479.489000, cash_assets=30_205.731000, cash_liabilities=27_839.529000, net_income=7_090.811000)),
    dict(ticker="TTLS.SN", year=2023, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240430_-_etats_financiers_-_exercice_2023_-_totalenergies_marketing_senegal.pdf",
         data=dict(total_assets=203_539.373000, equity=22_394.548000, financial_debt=5_162.572000, cash_assets=10_202.457000, cash_liabilities=40_000.000000, net_income=4_222.465000)),
    dict(ticker="TTLS.SN", year=2022, framework="syscohada", scope="social", doc_url="https://www.brvm.org/sites/default/files/20240430_-_etats_financiers_-_exercice_2023_-_totalenergies_marketing_senegal.pdf",
         data=dict(total_assets=199_056.097000, equity=26_647.118000, financial_debt=4_088.969000, cash_assets=20_079.263000, cash_liabilities=50_000.000000, net_income=8_475.035000)),
]


def _retry(db: Session, fn, tries: int = 3):
    for k in range(tries):
        try:
            return fn()
        except DBAPIError:
            db.rollback()
            if k == tries - 1:
                raise


def _quality(title: str) -> tuple[int, int]:
    t = title.lower()
    return (1 if "annule et remplace" in t or "annulé et remplacé" in t else 0, 1 if "approuv" in t else 0)


# Ecobank Transnational publie en dollars américains : ses chiffres ne sont pas en FCFA et ne doivent pas être mêlés aux autres.
NON_FCFA_REPORTERS = {"ETIT"}
UNRELIABLE = ("total passif ≠ total actif", "total_assets: colonnes collées", "equity: colonnes collées")


def unreliable_reason(data: dict, warnings: list[str]) -> str | None:
    """Une lecture douteuse vaut moins que pas de lecture : un ROE faux est pire qu'un ROE absent."""
    if data.get("total_assets") is None or data["total_assets"] <= 0:
        return "total actif nul ou négatif"
    if data.get("equity") is None:
        return "capitaux propres absents"
    ta, eq = data["total_assets"], data["equity"]
    if abs(eq) > 1.5 * ta or abs(eq) < 1e-4 * ta:
        return "capitaux propres incohérents avec le total actif (unité ou colonne mal lue)"
    if any(w.startswith(u) for w in warnings for u in UNRELIABLE):
        return "lecture à vérifier (total passif différent du total actif ou colonnes collées)"
    return None


def _fix_orientation(parsed: dict, ticker: str, sika: dict) -> None:
    """Colonnes N et N-1 inversées : si le résultat net de référence de chaque année colle mieux avec l'ordre inverse, on échange."""
    y, c, p = parsed["year"], parsed["current"], parsed["previous"]
    rc, rp, nc, npv = sika.get((ticker, y)), sika.get((ticker, y - 1)), c.get("net_income"), p.get("net_income")
    if not (rc and rp and nc and npv):
        return
    err = lambda x, r: min(abs(x - r) / abs(r), 5.0)
    straight, swapped = err(nc, rc) + err(npv, rp), err(npv, rc) + err(nc, rp)
    if swapped < 0.15 and swapped < straight / 3:
        parsed["current"], parsed["previous"] = p, c
        parsed["warnings"] = parsed["warnings"] + ["colonnes N / N-1 inversées d'après le résultat net de référence"]


def build_records(docs: list[dict], code_to_ticker: dict[str, str], sika_net_income: dict[tuple[str, int], float]) -> tuple[list[dict], Counter, list[str]]:
    """docs : {id, title, ticker, text, published_at, url}. -> (enregistrements candidats, motifs d'échec, titres non liés)."""
    records, skipped, unlinked = [], Counter(), []
    for d in docs:
        # le titre du document nomme la société : il prime sur le ticker enregistré à la collecte (qui peut être erroné : Unilever / Uniwax)
        code = code_from_title(d["title"])
        ticker = code_to_ticker.get(code) if code else None
        if not ticker:
            ticker = d.get("ticker")
        if not ticker:
            skipped["société non reconnue"] += 1
            unlinked.append(d["title"])
            continue
        if ticker.split(".")[0] in NON_FCFA_REPORTERS:
            skipped["états publiés en devise étrangère (USD)"] += 1
            continue
        parsed, why = parse_statement(d["title"], d["text"] or "")
        if parsed is None:
            skipped[why] += 1
            continue
        _fix_orientation(parsed, ticker, sika_net_income)
        for col, data in (("current", parsed["current"]), ("previous", parsed["previous"])):
            if not data or "total_assets" not in data:
                continue
            data = {k: v for k, v in data.items() if not (k in ("equity", "net_income") and v == 0)}  # « 0 » lu à la place d'un chiffre
            why_not = unreliable_reason(data, parsed["warnings"])
            if why_not:
                skipped[why_not] += 1
                continue
            year = parsed["year"] - (1 if col == "previous" else 0)
            ref = sika_net_income.get((ticker, year))
            ni = data.get("net_income")
            match = 0 if (ref is None or ni is None or abs(ref) < 1 or abs(ni - ref) / abs(ref) < 0.05) else 1
            records.append({"ticker": ticker, "year": year, "data": data, "framework": parsed["framework"], "scope": parsed["scope"],
                            "ref_ni": ref, "from_previous": col == "previous", "doc_url": d["url"], "title": d["title"], "warnings": parsed["warnings"], "evidence": parsed["evidence"],
                            "rank": (1 if col == "previous" else 0, match, -_quality(d["title"])[0], -_quality(d["title"])[1],
                                     -sum(f in data for f in FIELDS), -(d["published_at"].timestamp() if d.get("published_at") else 0))})
    return records, skipped, unlinked


def _in_range(ta_m: float) -> bool:
    return TOTAL_ASSETS_RANGE_M[0] <= abs(ta_m) <= TOTAL_ASSETS_RANGE_M[1]


def harmonize_units(records: list[dict]) -> tuple[list[dict], Counter]:
    """Cohérence d'un titre d'un exercice à l'autre.
    1) résultat net de référence (Sika) : signe inversé corrigé ; unité ×1000 / ×1 000 000 corrigée si le total actif reste plausible,
       sinon le résultat net est jugé mal lu et supprimé ;
    2) total actif très éloigné de la médiane des exercices (ancrés sur la référence de préférence) : problème d'unité, corrigé
       (×1000, ×1 000 000 ou l'inverse) seulement si cela ramène près de la médiane, sinon l'enregistrement est écarté ;
    3) même total actif deux années de suite : une colonne a été lue deux fois, on garde la première année."""
    skipped = Counter()
    for r in records:
        r["anchored"] = False
        ni, ref = r["data"].get("net_income"), r.get("ref_ni")
        if not (ni and ref):
            continue
        if abs(ni + ref) <= 0.02 * abs(ref):
            r["data"]["net_income"] = ni = -ni
            r["warnings"] = r["warnings"] + ["signe du résultat net corrigé d'après la référence"]
        if 0.8 <= ni / ref <= 1.25:
            r["anchored"] = True
            continue
        f = next((f for f in (1e3, 1e6, 1e-3, 1e-6) if 0.8 <= ni * f / ref <= 1.25), None)
        if f and _in_range(r["data"]["total_assets"] * f):
            r["data"] = {k: v * f for k, v in r["data"].items()}
            r["warnings"] = r["warnings"] + [f"unité corrigée (×{f:g}) d'après le résultat net de référence"]
            r["anchored"] = True
        elif f:       # le total actif est déjà à la bonne échelle : c'est le résultat net qui est mal lu
            r["data"].pop("net_income")
            r["warnings"] = r["warnings"] + ["résultat net écarté (échelle incohérente avec la référence)"]
        elif "résultat net : unité de la ligne rectifiée" in r["warnings"] and not 0.4 <= ni / ref <= 2.5:
            # unité de la ligne devinée et résultat éloigné de la référence : lecture douteuse
            r["data"].pop("net_income")
            r["warnings"] = r["warnings"] + ["résultat net écarté (incohérent avec la référence)"]
    for r in records:       # un résultat net douteux est retiré plutôt que publié : un ROE faux est pire qu'un ROE absent
        ni = r["data"].get("net_income")
        if ni is None or r["anchored"]:
            continue
        if abs(ni) < 0.5 and abs(r["data"]["total_assets"]) >= 5000:       # « 0 » / « -0 » : colonne vide ou lecture ratée
            r["data"].pop("net_income")
            r["warnings"] = r["warnings"] + ["résultat net écarté (valeur nulle, lecture douteuse)"]
        elif "net_income: colonnes collées, coupure estimée" in r["warnings"]:
            r["data"].pop("net_income")
            r["warnings"] = r["warnings"] + ["résultat net écarté (coupure des colonnes incertaine)"]
    by_t: dict[str, list[dict]] = {}
    for r in records:
        by_t.setdefault(r["ticker"], []).append(r)
    out = []
    for ticker, rs in by_t.items():
        rs = sorted(rs, key=lambda r: (r["year"], r["rank"]))
        anchors = {r["year"]: r["data"]["total_assets"] for r in rs if r["anchored"]}
        pool = anchors if len(anchors) >= 2 else {r["year"]: r["data"]["total_assets"] for r in rs}
        kept = []
        if len(pool) < 3 and not anchors:
            kept = rs
        else:
            med = float(np.median(list(pool.values())))
            for r in rs:
                ta = r["data"]["total_assets"]
                if r["anchored"] or med / 8 <= ta <= med * 8:
                    kept.append(r)
                    continue
                f = next((f for f in (1e3, 1e-3, 1e6, 1e-6) if med / 4 <= ta * f <= med * 4), None)
                if f is None:
                    skipped["unité incohérente avec les autres exercices du titre"] += 1
                    continue
                r["data"] = {k: v * f for k, v in r["data"].items()}
                r["warnings"] = r["warnings"] + [f"unité corrigée (×{f:g}) d'après les autres exercices"]
                kept.append(r)
        last_year, last_ta = None, None
        for r in kept:                    # triés par année : même total actif l'année suivante = colonne lue deux fois
            ta = r["data"]["total_assets"]
            if last_ta is not None and r["year"] - last_year == 1 and abs(ta - last_ta) < 1e-6 * max(1.0, abs(ta)):
                skipped["total actif identique à l'exercice précédent (colonne lue deux fois)"] += 1
                continue
            if last_year != r["year"]:
                last_year, last_ta = r["year"], ta
            out.append(r)
        # mêmes chiffres dans des années non consécutives : colonne d'un autre exercice relue
        mine = [r for r in out if r["ticker"] == ticker]
        seen_pair: dict[tuple, int] = {}
        drop = set()
        for r in sorted(mine, key=lambda r: r["year"]):
            key = (round(r["data"]["total_assets"], 3), round(r["data"].get("equity") or 0, 3))
            if key in seen_pair and seen_pair[key] != r["year"] and not r["anchored"]:
                drop.add(id(r))
                skipped["mêmes total actif et capitaux propres qu'un autre exercice (colonne relue)"] += 1
            else:
                seen_pair.setdefault(key, r["year"])
        out = [r for r in out if id(r) not in drop]
        mine = [r for r in out if r["ticker"] == ticker]
        by_ni: dict[float, set] = {}
        for r in mine:
            ni = r["data"].get("net_income")
            if ni:
                by_ni.setdefault(round(ni, 3), set()).add(r["year"])
        for r in mine:        # même résultat net deux années : l'une des lectures est fausse, on n'en garde aucune
            ni = r["data"].get("net_income")
            if ni and len(by_ni[round(ni, 3)]) > 1 and not r["anchored"]:
                r["data"].pop("net_income")
                r["warnings"] = r["warnings"] + ["résultat net écarté (identique à un autre exercice)"]
    # mêmes chiffres pour deux titres la même année : un document est rattaché à la mauvaise société (ex. un PDF « Unilever » qui contient
    # les comptes d'Uniwax). On garde le titre dont les exercices voisins (±2 ans) sont de même ordre de grandeur ; à égalité, aucun.
    def _key(r):
        return (r["year"], round(r["data"]["total_assets"], 3), round(r["data"].get("equity") or 0, 3))

    def _support(r):
        return sum(1 for o in out if o["ticker"] == r["ticker"] and o is not r and 0 < abs(o["year"] - r["year"]) <= 2
                   and 0.6 <= o["data"]["total_assets"] / r["data"]["total_assets"] <= 1.7)
    owners: dict[tuple, list] = {}
    for r in out:
        owners.setdefault(_key(r), []).append(r)
    drop = set()
    for rs in owners.values():
        if len({r["ticker"] for r in rs}) < 2:
            continue
        scores = {r["ticker"]: _support(r) for r in rs}
        best = max(scores.values())
        winners = [t for t, v in scores.items() if v == best and best > 0]
        for r in rs:
            if len(winners) != 1 or r["ticker"] != winners[0]:
                drop.add(id(r))
    if drop:
        out = [r for r in out if id(r) not in drop]
        skipped["mêmes chiffres pour deux sociétés (document mal rattaché)"] += len(drop)
    return out, skipped


def choose_best(records: list[dict]) -> list[dict]:
    best: dict[tuple[str, int], dict] = {}
    for r in sorted(records, key=lambda r: r["rank"]):
        best.setdefault((r["ticker"], r["year"]), r)
    return list(best.values())


def validate_continuity(chosen: list[dict]) -> tuple[list[dict], Counter]:
    """Contrôles d'une année sur l'autre sur les exercices RETENUS (après choose_best), à périmètre identique (social / consolidé).
    Principe : un ROE faux est pire qu'un ROE absent, mais un vrai redressement (augmentation de capital, dividende exceptionnel)
    doit être conservé. On n'écarte donc que ce qui n'est expliqué ni par le résultat net ni par l'année suivante.
      A) mêmes total actif et capitaux propres (au million près) sur deux exercices d'un titre : une colonne a été relue, aucun des
         deux n'est fiable (deux lectures d'une même colonne diffèrent souvent de quelques décimales) ;
      B) rupture des capitaux propres : variation non expliquée par le résultat net (écart > 20 % du total actif ; sans résultat
         net, variation > 50 % du total actif) ET changement de signe ou facteur > 2,5 / < 0,4. Conservée si l'exercice suivant la
         confirme (même enchaînement), ou si c'est le dernier exercice et que le résultat net existe ; écartée sinon ;
      D) mêmes capitaux propres (au million près) que l'exercice précédent alors que le total actif a changé de plus de 1 % :
         la colonne des capitaux propres de l'exercice est celle de l'année d'avant, l'exercice est écarté ;
      C) pic du total actif : plus de 2,2 fois (ou moins de 1/2,2) tous ses voisins (±2 ans, même périmètre), avec au moins un
         voisin avant ET un après (sinon c'est peut-être un vrai changement de niveau)."""
    skipped = Counter()
    drop: set[int] = set()
    by_t: dict[str, list[dict]] = {}
    for r in chosen:
        by_t.setdefault(r["ticker"], []).append(r)
    for rs in by_t.values():
        rs.sort(key=lambda r: r["year"])
        groups: dict[tuple, list[dict]] = {}
        for r in rs:
            if r["data"].get("equity") is not None:
                groups.setdefault((round(r["data"]["total_assets"]), round(r["data"]["equity"])), []).append(r)
        for g in groups.values():
            if len(g) > 1:
                for r in g:
                    drop.add(id(r))
                skipped["mêmes total actif et capitaux propres qu'un autre exercice (colonne relue)"] += len(g)
        idx = {(r["scope"], r["year"]): r for r in rs if id(r) not in drop}
        for r in rs:                                                      # D) capitaux propres recopiés de l'exercice précédent
            p_ = idx.get((r["scope"], r["year"] - 1))
            if (p_ is not None and id(p_) not in drop and id(r) not in drop and r["data"].get("equity") is not None
                    and p_["data"].get("equity") is not None and round(r["data"]["equity"]) == round(p_["data"]["equity"])
                    and abs(r["data"]["total_assets"] - p_["data"]["total_assets"]) > 0.01 * abs(r["data"]["total_assets"])):
                drop.add(id(r))
                skipped["capitaux propres identiques à l'exercice précédent (colonne probablement relue)"] += 1
        idx = {k: v for k, v in idx.items() if id(v) not in drop}
        for r in rs:                                                      # C) pic du total actif
            if id(r) in drop:
                continue
            ta = r["data"]["total_assets"]
            side = {sgn: [ta / o["data"]["total_assets"] for k in (1, 2)
                          if (o := idx.get((r["scope"], r["year"] + sgn * k))) and o["data"]["total_assets"] > 0]
                    for sgn in (-1, 1)}
            ratios = side[-1] + side[1]
            if side[-1] and side[1] and (all(x > 2.2 for x in ratios) or all(x < 1 / 2.2 for x in ratios)):
                drop.add(id(r))
                skipped["total actif isolé très éloigné des exercices voisins (lecture douteuse)"] += 1
        for r in rs:                                                      # B) rupture des capitaux propres
            if id(r) in drop or r["data"].get("equity") is None:
                continue
            p = idx.get((r["scope"], r["year"] - 1))
            if p is None or id(p) in drop or p["data"].get("equity") is None:
                continue
            ta, eq, eq_p, ni = r["data"]["total_assets"], r["data"]["equity"], p["data"]["equity"], r["data"].get("net_income")
            delta = eq - eq_p
            explained = abs(delta - ni) <= 0.2 * ta if ni is not None else abs(delta) <= 0.5 * ta
            jump = eq * eq_p < 0 or eq_p == 0 or not 0.4 <= eq / eq_p <= 2.5
            if explained or not jump:
                continue
            n = idx.get((r["scope"], r["year"] + 1))
            if n is not None and id(n) not in drop and n["data"].get("equity") is not None:
                confirmed = abs(n["data"]["equity"] - eq - (n["data"].get("net_income") or 0.0)) <= 0.2 * n["data"]["total_assets"]
            else:
                confirmed = ni is not None
            if not confirmed:
                drop.add(id(r))
                skipped["capitaux propres en rupture avec l'exercice précédent (non expliquée par le résultat net)"] += 1
    return [r for r in chosen if id(r) not in drop], skipped


def upsert_balance_sheets(db: Session, chosen: list[dict]) -> int:
    changed = 0
    known = {(b.ticker, b.year): b for b in db.scalars(select(BalanceSheet))}
    for r in chosen:
        values = {f: r["data"].get(f) for f in FIELDS}
        values.update(framework=r["framework"], scope=r["scope"], from_previous_column=r["from_previous"], doc_url=r["doc_url"])
        old = known.get((r["ticker"], r["year"]))
        if old is None:
            db.add(BalanceSheet(ticker=r["ticker"], year=r["year"], **values))
            changed += 1
        elif any(getattr(old, k) != v for k, v in values.items()):
            for k, v in values.items():
                setattr(old, k, v)
            changed += 1
    db.commit()
    return changed


def purge_stale(db: Session, chosen: list[dict], only_ticker: str | None = None) -> int:
    """Supprime les lignes enregistrées lors d'une lecture précédente et qui ne sont plus retenues (lecture désormais écartée)."""
    keep = {(r["ticker"], r["year"]) for r in chosen}
    removed = 0
    for b in db.scalars(select(BalanceSheet)).all():
        if only_ticker and b.ticker != only_ticker.upper():
            continue
        if (b.ticker, b.year) not in keep:
            db.delete(b)
            removed += 1
    db.commit()
    return removed


def run(db: Session, only_ticker: str | None = None, dry_run: bool = False) -> dict:
    """Relit tous les états déjà en base (aucun téléchargement) et met à jour balance_sheets."""
    code_to_ticker = {c: t for c, t in _retry(db, lambda: db.execute(select(Instrument.code, Instrument.ticker)).all())}
    db.commit()
    sika = {(f.ticker, f.year): f.net_income for f in _retry(db, lambda: db.scalars(select(FinancialStatement)).all()) if f.net_income}
    db.commit()
    ids = _retry(db, lambda: list(db.scalars(select(Document.id).where(Document.doc_type == "etats_financiers",
                                                                         Document.text.is_not(None), Document.needs_ocr.is_(False)))))
    db.commit()
    records, skipped, unlinked, n_docs = [], Counter(), [], 0
    for k in range(0, len(ids), CHUNK):
        chunk = ids[k:k + CHUNK]
        rows = _retry(db, lambda: db.execute(select(Document.id, Document.title, Document.ticker, Document.text, Document.published_at,
                                                    Document.url).where(Document.id.in_(chunk))).all())
        db.commit()
        docs = [dict(zip(("id", "title", "ticker", "text", "published_at", "url"), r)) for r in rows]
        recs, sk, un = build_records(docs, code_to_ticker, sika)
        records += recs; skipped += sk; unlinked += un; n_docs += len(docs)
    if only_ticker:
        records = [r for r in records if r["ticker"] == only_ticker.upper()]
    records, sk2 = harmonize_units(records)
    skipped += sk2
    chosen, sk3 = validate_continuity(choose_best(records))
    skipped += sk3
    hand = [dict(m, from_previous=False, ref_ni=None, title="saisie manuelle", warnings=["saisi à la main depuis le PDF"], evidence={})
            for m in MANUAL_STATEMENTS
            if m["ticker"] in set(code_to_ticker.values()) and (not only_ticker or m["ticker"] == only_ticker.upper())]
    if hand:
        keys = {(m["ticker"], m["year"]) for m in hand}
        chosen = [r for r in chosen if (r["ticker"], r["year"]) not in keys] + hand
        skipped["saisis à la main (PDF scanné)"] += len(hand)
    manual = [r for r in chosen if (r["ticker"], r["year"]) in MANUAL_EXCLUSIONS]
    if manual:
        chosen = [r for r in chosen if (r["ticker"], r["year"]) not in MANUAL_EXCLUSIONS]
        skipped["écarté après vérification manuelle (lecture automatique reconnue fausse)"] += len(manual)
    changed = 0 if dry_run else upsert_balance_sheets(db, chosen) + purge_stale(db, chosen, only_ticker)
    return {"n_docs": n_docs, "n_candidates": len(records), "n_rows": len(chosen), "changed": changed, "skipped": skipped,
            "unlinked": sorted(set(unlinked)), "chosen": chosen,
            "ocr_pending": _retry(db, lambda: db.scalar(select(func.count()).select_from(Document).where(
                Document.doc_type == "etats_financiers", Document.needs_ocr.is_(True))))}
