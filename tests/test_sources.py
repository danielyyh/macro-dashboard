"""Parser tests against payloads shaped like each source's real response (no network)."""
import json

import pandas as pd
import pytest

from pipeline import sources


@pytest.mark.parametrize("label", ["2026-Q3", "2026Q3", "2026 3Q"])
def test_quarter_start_formats(label):
    assert sources.quarter_start(label) == pd.Timestamp("2026-07-01")


def test_parse_fred_csv_drops_missing_values():
    text = "observation_date,DGS10\n2026-12-05,4.98\n2026-12-08,.\n2026-12-09,5.01\n"
    s = sources.parse_fred_csv(text)
    assert list(s.values) == [4.98, 5.01]
    assert s.index[-1] == pd.Timestamp("2026-12-09")


def test_parse_bis_csv_splits_by_country():
    text = ("FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
            "D,US,2026-11-30,3.875\nD,XM,2026-11-30,2.5\nD,XM,2026-12-01,2.5\nD,XM,2026-12-01,2.5\n")
    out = sources.parse_bis_csv(text)
    assert set(out) == {"US", "XM"}
    assert len(out["XM"]) == 2          # duplicate date removed
    assert out["US"].iloc[-1] == 3.875


def test_parse_oecd_csv():
    text = ("STRUCTURE,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
            "DATAFLOW,USA,2026-Q2,2.19\nDATAFLOW,USA,2026-Q3,2.29\nDATAFLOW,CHN,2026-Q3,4.5\n")
    out = sources.parse_oecd_csv(text)
    assert out["USA"].index[-1] == pd.Timestamp("2026-07-01")
    assert out["CHN"].iloc[0] == 4.5


def test_parse_eurostat_json():
    payload = {
        "value": {"0": 1.2, "1": 1.3},
        "dimension": {"time": {"category": {"index": {"2026-Q2": 0, "2026-Q3": 1}}}},
    }
    s = sources.parse_eurostat_json(json.dumps(payload))
    assert s.to_dict() == {pd.Timestamp("2026-04-01"): 1.2, pd.Timestamp("2026-07-01"): 1.3}


def test_parse_singstat_picks_real_gdp_row():
    payload = {"Data": {"row": [
        {"rowText": "GDP At Current Market Prices", "columns": [{"key": "2026 3Q", "value": "18.3"}]},
        {"rowText": "GDP In Chained (2015) Dollars",
         "columns": [{"key": "1999 4Q", "value": "7.0"}, {"key": "2026 2Q", "value": "5.0"},
                     {"key": "2026 3Q", "value": "6.1"}]},
    ]}}
    s = sources.parse_singstat_json(json.dumps(payload))
    assert s.iloc[-1] == 6.1
    assert s.index[0] == pd.Timestamp("2026-04-01")   # pre-2000 history trimmed


def test_parse_fred_api_json_drops_missing_values():
    payload = {"observations": [{"date": "2026-12-08", "value": "."}, {"date": "2026-12-09", "value": "5.01"}]}
    s = sources.parse_fred_api_json(json.dumps(payload))
    assert s.to_dict() == {pd.Timestamp("2026-12-09"): 5.01}


def test_fred_uses_api_when_key_is_set(monkeypatch):
    calls = []
    monkeypatch.setenv("FRED_API_KEY", "secret123")
    monkeypatch.setattr(sources, "_get", lambda url, **p: calls.append((url, p)) or json.dumps(
        {"observations": [{"date": "2026-12-09", "value": "1"}]}))
    sources.fred("DGS10")
    assert calls[0][0].startswith("https://api.stlouisfed.org/")
    assert calls[0][1]["series_id"] == "DGS10"


class _FakeSession:
    def __init__(self, exc=None, response=None):
        self.exc, self.response, self.calls = exc, response, 0

    def get(self, *a, **k):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.response


def test_unresponsive_host_is_skipped_for_the_rest_of_the_run(monkeypatch):
    import requests
    fake = _FakeSession(exc=requests.Timeout("https://slow.example/x?api_key=secret123"))
    monkeypatch.setattr(sources, "SESSION", fake)
    monkeypatch.setattr(sources, "_down_hosts", set())
    with pytest.raises(sources.SourceError) as first:
        sources._get("https://slow.example/a", api_key="secret123")
    with pytest.raises(sources.SourceError, match="skipped"):
        sources._get("https://slow.example/b")
    assert fake.calls == 1
    assert "secret123" not in str(first.value)


def test_http_errors_never_include_the_api_key(monkeypatch):
    class Resp:
        ok, status_code, text = False, 400, "Bad request for /fred?api_key=secret123&x=1"
    monkeypatch.setattr(sources, "SESSION", _FakeSession(response=Resp()))
    monkeypatch.setattr(sources, "_down_hosts", set())
    with pytest.raises(sources.SourceError) as err:
        sources._get("https://api.example/fred", api_key="secret123")
    assert "secret123" not in str(err.value) and "HTTP 400" in str(err.value)
