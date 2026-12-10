"""Data checks run on every series before it is published."""
from __future__ import annotations

import pandas as pd

from .config import STALE_AFTER_DAYS, Indicator

# Plausible bounds per unit; anything outside is almost certainly a source error.
BOUNDS = {"%": (-40.0, 60.0), "index": (0.0, 1e6), "fx": (0.0, 1e4)}
MIN_POINTS = {"D": 250, "M": 24, "Q": 8}


def age_days(s: pd.Series, today: pd.Timestamp) -> int:
    return int((today.normalize() - s.index[-1].normalize()).days)


def is_stale(s: pd.Series, frequency: str, today: pd.Timestamp) -> bool:
    return age_days(s, today) > STALE_AFTER_DAYS[frequency]


def check(s: pd.Series, ind: Indicator, today: pd.Timestamp) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors mean the series is not published."""
    errors: list[str] = []
    warnings: list[str] = []
    if s.empty:
        return ["no data returned"], warnings
    if len(s) < MIN_POINTS[ind.frequency]:
        errors.append(f"only {len(s)} observations")
    lo, hi = BOUNDS[ind.unit]
    bad = s[(s < lo) | (s > hi)]
    if not bad.empty:
        errors.append(f"{len(bad)} values outside {lo}..{hi}, e.g. {bad.iloc[0]} on {bad.index[0].date()}")
    if s.index[-1] > today + pd.Timedelta(days=1):
        errors.append(f"latest date {s.index[-1].date()} is in the future")
    if is_stale(s, ind.frequency, today):
        warnings.append(f"latest observation is {age_days(s, today)} days old")
    return errors, warnings
