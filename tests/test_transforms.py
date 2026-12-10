import math

import pandas as pd
import pytest

from pipeline import transforms as t


@pytest.mark.parametrize("latest,previous,unit,expected", [
    (3.1, 3.4, "pp", -0.3),        # inflation falls 0.3 percentage points
    (4.00, 4.25, "bp", -25.0),     # a 25 bp rate cut
    (5050, 5000, "pct", 1.0),      # index up 1%
    (18, 15, "pts", 3.0),          # VIX up 3 points
])
def test_change_units(latest, previous, unit, expected):
    assert t.change(latest, previous, unit) == pytest.approx(expected)


def test_change_handles_missing_values():
    assert t.change(1.0, None, "pp") is None
    assert t.change(1.0, math.nan, "bp") is None
    assert t.change(1.0, 0.0, "pct") is None


def test_change_rejects_unknown_unit():
    with pytest.raises(ValueError):
        t.change(1, 2, "furlongs")


def test_to_yoy_monthly():
    idx = pd.date_range("2024-01-01", periods=13, freq="MS")
    s = pd.Series([100.0] * 12 + [103.0], index=idx)
    yoy = t.to_yoy(s, "M")
    assert len(yoy) == 1
    assert yoy.iloc[0] == pytest.approx(3.0)
    assert yoy.index[0] == pd.Timestamp("2025-01-01")


@pytest.mark.parametrize("date,freq,label", [
    ("2026-07-01", "Q", "Q3 2026"),
    ("2026-10-01", "M", "Oct 2026"),
    ("2026-12-09", "D", "9 Dec 2026"),
])
def test_period_label(date, freq, label):
    assert t.period_label(pd.Timestamp(date), freq) == label


def test_compact_keeps_recent_daily_and_weekly_history():
    idx = pd.bdate_range("2015-01-01", "2026-12-10")
    s = pd.Series(range(len(idx)), index=idx, dtype=float)
    c = t.compact(s, "D", daily_years=5)
    recent = c[c.index >= pd.Timestamp("2022-01-01")]
    old = c[c.index < pd.Timestamp("2021-01-01")]
    assert len(recent) == len(s[s.index >= pd.Timestamp("2022-01-01")])
    assert old.index.to_series().diff().dropna().dt.days.min() >= 7
    assert c.iloc[-1] == s.iloc[-1]


def test_compact_leaves_monthly_untouched():
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-01-01", "2026-02-01"]))
    assert t.compact(s, "M").equals(s)


def test_snapshot():
    idx = pd.to_datetime(["2025-10-01", "2026-09-01", "2026-10-01"])
    s = pd.Series([2.0, 3.0, 3.5], index=idx)
    snap = t.snapshot(s, "M", "pp")
    assert snap["value"] == 3.5
    assert snap["period"] == "Oct 2026"
    assert snap["previous"] == {"value": 3.0, "date": "2026-09-01"}
    assert snap["change"] == pytest.approx(0.5)
    assert snap["change_1y"] == pytest.approx(1.5)


def test_snapshot_single_observation():
    s = pd.Series([1.0], index=pd.to_datetime(["2026-10-01"]))
    snap = t.snapshot(s, "M", "pp")
    assert snap["previous"] is None and snap["change"] is None and snap["change_1y"] is None
