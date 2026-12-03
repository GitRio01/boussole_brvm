import pandas as pd
import pytest

from scripts import download_sika_history as dl


class FakeResp:
    def __init__(self, payload, status=200): self._p, self.status_code = payload, status
    def json(self): return self._p
    def raise_for_status(self): pass


class FakeSession:
    """Renvoie des cours seulement pour les tickers `known`, par tranche de dates."""
    def __init__(self, known, status=200): self.known, self.calls, self.status = set(known), [], status
    def post(self, url, json, timeout):
        self.calls.append(json)
        if self.status != 200:
            return FakeResp({}, self.status)
        if json["ticker"] not in self.known:
            return FakeResp({"error": False, "lst": []})
        return FakeResp({"lst": [{"Date": "05/01/2026", "Open": 1, "High": 2, "Low": 1, "Close": 2, "Volume": 3}]})


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(dl.time, "sleep", lambda s: None)


def test_ticker_lists_are_clean():
    codes = list(dl.SECURITIES)
    assert len(codes) == len(set(codes))
    assert not {"HFC", "IBIC", "SICB", "SGBF"} & set(codes)
    assert {"ECOC", "ETIT", "LNBB", "NTLC", "SEMC", "STBC", "ORGT"} <= set(codes)
    assert {"BRVMC", "BRVM30", "BRVMPR"} <= set(dl.INDICES)
    assert dl.candidates("ORGT")[0] == "ORGT.tg" and dl.candidates("BRVMPR")[0] == "BRVMPR"


def test_suffix_fallback_finds_right_variant():
    s = FakeSession({"ECOC.tg"})                       # 1re variante (.ci) vide, 2e (.tg) valide
    df = dl.resolve_and_download(s, "ECOC", "2026-01-01", "2026-02-01")
    assert df is not None and df["ticker"].iloc[0] == "ECOC.tg"


def test_index_variant_fallback():
    s = FakeSession({"BRVM-PRES"})
    df = dl.resolve_and_download(s, "BRVMPR", "2026-01-01", "2026-02-01")
    assert df is not None and df["ticker"].iloc[0] == "BRVM-PRES"


def test_unknown_everywhere_returns_none():
    assert dl.resolve_and_download(FakeSession(set()), "NTLC", "2026-01-01", "2026-02-01") is None


def test_chunking_covers_range_without_overlap():
    s = FakeSession({"SNTS.sn"})
    dl.get_full_history(s, "SNTS.sn", "2025-01-01", "2025-12-31")
    spans = [(pd.Timestamp(c["datedeb"]), pd.Timestamp(c["datefin"])) for c in s.calls]
    assert spans[0][0] == pd.Timestamp("2025-01-01") and spans[-1][1] == pd.Timestamp("2025-12-31")
    assert all((b - a).days <= dl.CHUNK_DAYS for a, b in spans)
    assert all(spans[i + 1][0] == spans[i][1] + pd.Timedelta(days=1) for i in range(len(spans) - 1))


def test_forbidden_stops_instead_of_insisting():
    with pytest.raises(PermissionError):
        dl.get_chunk(FakeSession({"X"}, status=403), "X", "2026-01-01", "2026-02-01")


def test_partial_download_does_not_erase_other_tickers(tmp_path):
    out = tmp_path / "h.csv"
    old = pd.DataFrame({"ticker": ["AAA.ci", "SNTS.sn"], "date_parsed": pd.to_datetime(["2020-01-01", "2020-01-01"]),
                        "Close": [1, 2]})
    old.to_csv(out, index=False)
    new = pd.DataFrame({"ticker": ["SNTS.sn"] * 2, "date_parsed": pd.to_datetime(["2020-01-01", "2020-01-02"]),
                        "Close": [5, 6]})
    merged = dl.merge_into_existing(new, out)
    assert sorted(merged["ticker"]) == ["AAA.ci", "SNTS.sn", "SNTS.sn"] and merged[merged.ticker == "AAA.ci"].Close.iloc[0] == 1
