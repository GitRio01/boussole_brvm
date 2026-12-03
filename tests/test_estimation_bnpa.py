from types import SimpleNamespace as NS

from app.routers.fundamentals import estimate_eps
from app.schemas import FundamentalYear


def Y(year, ni, eps=None):
    return FundamentalYear(year=year, revenue=None, net_income=ni, eps=eps, dividend_ps=None, revenue_growth=None, net_income_growth=None,
                           net_margin=None, payout=None)


def bal(*pairs):
    return [NS(year=y, net_income=n) for y, n in pairs]


def test_estimation_quand_actions_stables():
    years = [Y(2018, 800.0), Y(2019, 900.0), Y(2021, 1000.0, 100.0), Y(2022, 1100.0, 110.0)]   # 10 M d'actions
    n = estimate_eps(years, bal((2021, 1000.0), (2018, 800.0), (2019, 900.0)))
    assert n == 2 and years[0].eps == 80.0 and years[0].eps_estimated and years[1].eps == 90.0 and not years[2].eps_estimated


def test_pas_d_estimation_si_actions_instables_split_ou_perimetre_different():
    base = lambda: [Y(2019, 900.0), Y(2021, 1000.0, 100.0), Y(2022, 1100.0, 55.0)]          # nombre d'actions ×2 : instable
    assert estimate_eps(base(), bal((2019, 900.0), (2021, 1000.0))) == 0
    ok = [Y(2019, 900.0), Y(2021, 1000.0, 100.0), Y(2022, 1100.0, 110.0)]
    assert estimate_eps(ok, bal((2019, 900.0), (2021, 1000.0)), has_split=True) == 0
    assert estimate_eps(ok, bal((2019, 900.0), (2021, 1500.0))) == 0                         # PDF ≠ Sika de +50 % : autre périmètre
    assert all(y.eps is None for y in ok[:1])
