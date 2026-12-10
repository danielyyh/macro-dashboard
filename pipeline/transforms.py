"""Pure calculations: year-on-year rates, unit-correct changes, period labels, compaction."""
from __future__ import annotations

import math

import pandas as pd

PERIODS_PER_YEAR = {"M": 12, "Q": 4}


def to_yoy(s: pd.Series, frequency: str) -> pd.Series:
    """Index level -> year-on-year % change."""
    n = PERIODS_PER_YEAR[frequency]
    return (s.pct_change(n, fill_method=None) * 100).dropna()


def change(latest: float, previous: float | None, unit: str) -> float | None:
    """Change between two observations, in the unit the indicator is quoted in.

    pp  -> percentage points   (3.4% -> 3.1% is -0.3 pp)
    bp  -> basis points        (4.25% -> 4.00% is -25 bp)
    pct -> percent change      (5000 -> 5050 is +1.0%)
    pts -> absolute points     (VIX 15 -> 18 is +3 pts)
    """
    if previous is None or _missing(latest) or _missing(previous):
        return None
    if unit == "pp" or unit == "pts":
        return latest - previous
    if unit == "bp":
        return (latest - previous) * 100
    if unit == "pct":
        return None if previous == 0 else (latest / previous - 1) * 100
    raise ValueError(f"unknown change unit {unit!r}")


def _missing(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def value_on_or_before(s: pd.Series, when: pd.Timestamp) -> tuple[pd.Timestamp, float] | None:
    """Last observation on or before ``when``."""
    s = s[s.index <= when]
    if s.empty:
        return None
    return s.index[-1], float(s.iloc[-1])


def period_label(date: pd.Timestamp, frequency: str) -> str:
    """How the observation's period reads on the site: '9 Dec 2026', 'Oct 2026', 'Q3 2026'."""
    if frequency == "Q":
        return f"Q{date.quarter} {date.year}"
    if frequency == "M":
        return date.strftime("%b %Y")
    return f"{date.day} {date.strftime('%b %Y')}"


def compact(s: pd.Series, frequency: str, daily_years: int = 5) -> pd.Series:
    """Keep daily detail for recent years and weekly closes before that, to keep files small."""
    if frequency != "D" or s.empty:
        return s
    cutoff = s.index[-1] - pd.DateOffset(years=daily_years)
    old = s[s.index < cutoff].resample("W-FRI").last().dropna()
    return pd.concat([old, s[s.index >= cutoff]])


def snapshot(s: pd.Series, frequency: str, change_unit: str) -> dict:
    """Latest value, the change since the previous observation and over one year."""
    last_date, last = s.index[-1], float(s.iloc[-1])
    prev = (s.index[-2], float(s.iloc[-2])) if len(s) > 1 else None
    year_ago = value_on_or_before(s, last_date - pd.DateOffset(years=1))
    return {
        "value": last,
        "date": last_date.strftime("%Y-%m-%d"),
        "period": period_label(last_date, frequency),
        "previous": None if prev is None else {"value": prev[1], "date": prev[0].strftime("%Y-%m-%d")},
        "change": change(last, prev[1] if prev else None, change_unit),
        "change_1y": change(last, year_ago[1] if year_ago else None, change_unit),
    }
