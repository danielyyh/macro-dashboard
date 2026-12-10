import json

import pandas as pd
import pytest

from pipeline import build, sources
from pipeline.config import COUNTRIES, INDICATORS, US_CURVE

TODAY = pd.Timestamp("2026-12-10")


def test_indicator_ids_are_unique():
    ids = [i.id for i in INDICATORS]
    assert len(ids) == len(set(ids))


def test_every_source_has_a_fetcher():
    assert {i.source for i in INDICATORS} <= set(sources.FETCHERS)


@pytest.mark.parametrize("country", COUNTRIES)
def test_every_country_has_the_core_indicators(country):
    keys = {i.key for i in INDICATORS if i.country == country}
    assert {"gdp", "cpi", "equity"} <= keys


def test_recession_periods():
    idx = pd.date_range("2020-01-01", periods=6, freq="MS")
    s = pd.Series([0, 0, 1, 1, 0, 1], index=idx)
    assert build.recession_periods(s) == [["2020-03-01", "2020-04-30"], ["2020-06-01", None]]


def _fake_series(freq: str, unit: str = "%") -> pd.Series:
    if freq == "D":
        idx = pd.bdate_range(end=TODAY - pd.Timedelta(days=1), periods=800)
        return pd.Series(2.0 if unit == "%" else 100.0, index=idx)
    if freq == "M":
        return pd.Series(2.0, index=pd.date_range(end="2026-10-01", periods=60, freq="MS"))
    return pd.Series(1.5, index=pd.date_range(end="2026-07-01", periods=40, freq="QS"))


@pytest.fixture
def fake_sources(monkeypatch):
    by_code = {(i.source, i.code): (i.frequency, i.unit) for i in INDICATORS}
    failing = set()

    def fetch(source, code):
        if (source, code) in failing:
            raise RuntimeError("source down")
        return _fake_series(*by_code[(source, code)])

    monkeypatch.setattr(sources, "fetch", fetch)
    monkeypatch.setattr(sources, "prefetch_yahoo", lambda tickers: None)
    monkeypatch.setattr(sources, "fred", lambda code: (
        pd.Series([0, 1, 0], index=pd.date_range("2020-01-01", periods=3, freq="MS"))
        if code == "USREC" else _fake_series("D")))
    monkeypatch.setattr(build.transforms, "to_yoy", lambda s, f: s)
    return failing


def test_run_writes_all_files(tmp_path, fake_sources):
    assert build.run(tmp_path, today=TODAY) == 0
    snap = json.loads((tmp_path / "snapshot.json").read_text())
    assert set(snap["countries"]) == set(COUNTRIES)
    us_cpi = snap["countries"]["US"]["indicators"]["cpi"]
    assert us_cpi["change_unit"] == "pp" and us_cpi["period"] == "Oct 2026"
    assert snap["countries"]["SG"]["note"]
    for cc in COUNTRIES:
        assert (tmp_path / "series" / f"{cc}.json").exists()
    curve = json.loads((tmp_path / "us_curve.json").read_text())
    assert list(curve["curves"]["latest"]["yields"]) == [label for label, _ in US_CURVE]
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["summary"]["error"] == 0


def test_one_failing_source_is_recorded_not_fatal(tmp_path, fake_sources):
    fake_sources.add(("singstat_gdp", "M015631"))
    assert build.run(tmp_path, today=TODAY) == 0
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    failed = [s for s in manifest["series"] if s["status"] == "error"]
    assert [s["id"] for s in failed] == ["SG.gdp"]
    snap = json.loads((tmp_path / "snapshot.json").read_text())
    assert "gdp" not in snap["countries"]["SG"]["indicators"]


def test_widespread_failure_fails_the_run(tmp_path, fake_sources):
    fake_sources.update((i.source, i.code) for i in INDICATORS)
    assert build.run(tmp_path, today=TODAY) == 1
