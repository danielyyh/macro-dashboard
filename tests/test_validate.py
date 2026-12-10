import pandas as pd

from pipeline.config import Indicator
from pipeline.validate import check, is_stale

TODAY = pd.Timestamp("2026-12-10")
CPI = Indicator("XX", "cpi", "CPI", "fred", "X", "M", "%", "pp")


def monthly(values, end="2026-10-01"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="MS"), dtype=float)


def test_clean_series_passes():
    errors, warnings = check(monthly([2.0] * 36), CPI, TODAY)
    assert errors == [] and warnings == []


def test_empty_series_is_an_error():
    errors, _ = check(pd.Series(dtype=float), CPI, TODAY)
    assert errors == ["no data returned"]


def test_too_few_points_is_an_error():
    errors, _ = check(monthly([2.0] * 5), CPI, TODAY)
    assert any("only 5" in e for e in errors)


def test_implausible_values_are_an_error():
    errors, _ = check(monthly([2.0] * 35 + [250.0]), CPI, TODAY)
    assert any("outside" in e for e in errors)


def test_future_dates_are_an_error():
    errors, _ = check(monthly([2.0] * 36, end="2027-06-01"), CPI, TODAY)
    assert any("future" in e for e in errors)


def test_old_data_is_a_warning_not_an_error():
    s = monthly([2.0] * 36, end="2026-03-01")
    errors, warnings = check(s, CPI, TODAY)
    assert errors == []
    assert is_stale(s, "M", TODAY)
    assert "days old" in warnings[0]


def test_daily_staleness_threshold():
    s = pd.Series([1.0], index=[TODAY - pd.Timedelta(days=3)])
    assert not is_stale(s, "D", TODAY)
    s = pd.Series([1.0], index=[TODAY - pd.Timedelta(days=30)])
    assert is_stale(s, "D", TODAY)
