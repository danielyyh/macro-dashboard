"""Plain-English readings of the data, written for everyday investors.

Each rule is deliberately simple and documented, so every sentence on the site can be traced
back to a number and a threshold. Rules return a sentence plus a short "chip" (label + tone)
the site shows next to the figure. Tones: neutral, good, warning, serious.
"""
from __future__ import annotations

import pandas as pd

from .transforms import period_label, value_on_or_before

# Central banks with an explicit 2% inflation target. Singapore (MAS) and China are compared
# with their own recent history instead.
INFLATION_TARGETS = {"US": 2.0, "EA": 2.0, "GB": 2.0, "JP": 2.0}

BANK = {"US": "the Fed", "EA": "the ECB", "GB": "the Bank of England", "JP": "the Bank of Japan",
        "SG": "MAS", "CN": "the People's Bank of China"}

# How each exchange rate is quoted: True if the pair rises when the local currency strengthens.
FX_UP_MEANS_STRONGER = {"EA": True, "GB": True, "JP": False, "SG": False, "CN": False}
CURRENCY = {"EA": "euro", "GB": "pound", "JP": "yen", "SG": "Singapore dollar", "CN": "yuan"}

# Thresholds (in the indicator's own units).
STEADY_PP = 0.3          # inflation move over 3 months that counts as rising/falling
NEAR_TARGET_PP = 0.5     # within this of target counts as "close to target"
GROWTH_BAND_PP = 0.5     # within this of the 10-year typical pace counts as "usual"
RECENT_MOVE_DAYS = 90    # a rate change this recent counts as "recently raised/cut"


def chip(label: str, tone: str = "neutral") -> dict:
    return {"label": label, "tone": tone}


def _month(d: pd.Timestamp) -> str:
    return d.strftime("%B %Y")


def _typical(s: pd.Series, years: int = 10) -> float:
    """Median over the last `years`, skipping 2020-21 so the pandemic doesn't distort 'normal'."""
    recent = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    recent = recent[(recent.index.year < 2020) | (recent.index.year > 2021)]
    return float(recent.median())


# --- Growth ----------------------------------------------------------------------------------

def growth(gdp: pd.Series) -> dict:
    v, d = float(gdp.iloc[-1]), gdp.index[-1]
    typical = _typical(gdp)
    if v < 0:
        pace, short, c = "and is smaller than a year ago", "the economy shrinking", chip("Shrinking", "serious")
    elif v > typical + GROWTH_BAND_PP:
        pace, short, c = "faster than its usual pace", "growth faster than usual", chip("Faster than usual")
    elif v < typical - GROWTH_BAND_PP:
        pace, short, c = "slower than its usual pace", "growth slower than usual", chip("Slower than usual", "warning")
    else:
        pace, short, c = "close to its usual pace", "growth at its usual pace", chip("Usual pace")
    text = (f"The economy was {abs(v):.1f}% {'larger' if v >= 0 else 'smaller'} in {period_label(d, 'Q')} "
            f"than a year earlier, {pace}" + ("" if v < 0 else f" (about {typical:.1f}% a year over the past decade)") + ".")
    return {"text": text, "chip": c, "short": short}


# --- Inflation -------------------------------------------------------------------------------

def inflation(cpi: pd.Series, country: str) -> dict:
    v, d = float(cpi.iloc[-1]), cpi.index[-1]
    earlier = value_on_or_before(cpi, d - pd.DateOffset(months=3))
    direction = "steady"
    if earlier is not None:
        diff = v - earlier[1]
        direction = "rising" if diff > STEADY_PP else "falling" if diff < -STEADY_PP else "steady"
    target = INFLATION_TARGETS.get(country)
    if target is not None:
        gap = v - target
        if abs(gap) <= NEAR_TARGET_PP:
            vs, level, c = f"close to {BANK[country]}'s {target:.0f}% target", "near target", chip("Near target", "good")
        elif gap > 0:
            vs, level = f"above {BANK[country]}'s {target:.0f}% target", "above target"
            c = chip("Above target", "warning" if gap > 1 else "neutral")
        else:
            vs, level, c = f"below {BANK[country]}'s {target:.0f}% target", "below target", chip("Below target")
    else:
        typical = _typical(cpi)
        if abs(v - typical) <= NEAR_TARGET_PP:
            vs, level = f"close to its 10-year norm of {typical:.1f}%", "near its norm"
        elif v > typical:
            vs, level = f"above its 10-year norm of {typical:.1f}%", "above its norm"
        else:
            vs, level = f"below its 10-year norm of {typical:.1f}%", "below its norm"
        c = chip(level[0].upper() + level[1:])
    text = f"Prices were {v:.1f}% higher in {period_label(d, 'M')} than a year earlier, {vs}."
    if earlier is not None:
        text += f" Inflation is {direction} (it was {earlier[1]:.1f}% three months before)."
    return {"text": text, "chip": c, "short": f"inflation {level} and {direction}", "direction": direction}


# --- Policy rate -----------------------------------------------------------------------------

def last_move(policy: pd.Series) -> tuple[pd.Timestamp, float] | None:
    """Date and size (in percentage points) of the most recent rate change."""
    changes = policy.diff()
    moves = changes[changes.abs() > 1e-9]
    if moves.empty:
        return None
    return moves.index[-1], float(moves.iloc[-1])


def policy(rate: pd.Series, cpi: pd.Series | None, country: str) -> dict:
    v, d = float(rate.iloc[-1]), rate.index[-1]
    bank = BANK[country]
    move = last_move(rate)
    year_ago = value_on_or_before(rate, d - pd.DateOffset(years=1))
    parts = []
    if move:
        when, size = move
        verb = "raised" if size > 0 else "cut"
        parts.append(f"{bank[0].upper()}{bank[1:]} last {verb} its interest rate by {abs(size) * 100:.0f} basis points "
                     f"in {_month(when)}, to {v:.2f}%.")
        if (d - when).days <= RECENT_MOVE_DAYS:
            short, c = f"{bank} recently {verb} rates", chip(f"Recently {verb}")
        else:
            short, c = f"{bank} on hold since {_month(when)}", chip("On hold")
    else:
        parts.append(f"{bank[0].upper()}{bank[1:]}'s interest rate is {v:.2f}%.")
        short, c = f"{bank} on hold", chip("On hold")
    if year_ago is not None:
        net = (v - year_ago[1]) * 100
        if abs(net) < 1:
            parts.append("It is where it was a year ago.")
        else:
            parts.append(f"That is {abs(net):.0f} basis points {'higher' if net > 0 else 'lower'} than a year ago.")
    if cpi is not None and not cpi.empty:
        real = v - float(cpi.iloc[-1])
        r = f"{real:+.1f}".replace("-", "−")
        if real > 0:
            parts.append(f"After inflation, the rate is {r}%: savers earn more than prices rise, "
                         "which tends to cool borrowing and spending.")
        else:
            parts.append(f"After inflation, the rate is {r}%: borrowing is cheap in real terms, "
                         "which tends to support spending.")
    return {"text": " ".join(parts), "chip": c, "short": short}


# --- US yield curve --------------------------------------------------------------------------

def curve(spread: pd.Series) -> dict:
    v = float(spread.iloc[-1])
    if v < 0:
        return {"text": f"The 10-year Treasury yield is {abs(v):.2f} points below the 2-year yield. This 'inverted' curve "
                        "means markets expect rates to fall, and it has come before most US recessions since the 1970s.",
                "chip": chip("Inverted", "warning")}
    return {"text": f"The 10-year Treasury yield is {v:.2f} points above the 2-year yield, the normal shape: lenders "
                    "ask for more to lend for longer.",
            "chip": chip("Normal shape")}


# --- Markets ---------------------------------------------------------------------------------

def equity(index: pd.Series, name: str) -> dict:
    v, d = float(index.iloc[-1]), index.index[-1]
    year = index[index.index >= d - pd.DateOffset(years=1)]
    high = float(year.max())
    drawdown = (1 - v / high) * 100
    ago = value_on_or_before(index, d - pd.DateOffset(years=1))
    text = f"The {name}"
    if ago is not None:
        ret = (v / ago[1] - 1) * 100
        text += f" is {'up' if ret >= 0 else 'down'} {abs(ret):.1f}% over the past year"
    if drawdown >= 20:
        c, tail = chip("Bear market", "serious"), f"and {drawdown:.0f}% below its 52-week high (a fall of 20% or more is called a bear market)."
    elif drawdown >= 10:
        c, tail = chip("Correction", "warning"), f"and {drawdown:.0f}% below its 52-week high (a fall of 10% or more is called a correction)."
    elif drawdown < 1:
        c, tail = chip("Near its high"), "and close to its 52-week high."
    else:
        c, tail = chip(f"{drawdown:.0f}% off its high"), f"and {drawdown:.1f}% below its 52-week high."
    return {"text": f"{text} {tail}" if ago is not None else f"{text} is {tail[4:]}", "chip": c}


def currency(fx: pd.Series, country: str) -> dict | None:
    if country not in CURRENCY:
        return None
    v, d = float(fx.iloc[-1]), fx.index[-1]
    ago = value_on_or_before(fx, d - pd.DateOffset(years=1))
    if ago is None:
        return None
    change = (v / ago[1] - 1) * 100
    if not FX_UP_MEANS_STRONGER[country]:
        change = (ago[1] / v - 1) * 100      # express as the local currency's own move
    name = CURRENCY[country]
    if abs(change) < 1:
        return {"text": f"The {name} is little changed against the US dollar over the past year.", "chip": chip("Stable")}
    verb = "strengthened" if change > 0 else "weakened"
    effect = ("making imports cheaper and exports pricier" if change > 0 else
              "making imports pricier and helping exporters")
    return {"text": f"The {name} has {verb} {abs(change):.1f}% against the US dollar over the past year, {effect}.",
            "chip": chip("Stronger" if change > 0 else "Weaker")}


def stress(vix: pd.Series | None, hy: pd.Series | None) -> dict | None:
    if vix is None or vix.empty:
        return None
    v = float(vix.iloc[-1])
    if v >= 35:
        mood, c = "high stress, the kind seen in sell-offs", chip("High stress", "serious")
    elif v >= 25:
        mood, c = "elevated nervousness", chip("Nervous", "warning")
    elif v >= 15:
        mood, c = "normal levels of uncertainty", chip("Normal")
    else:
        mood, c = "calm markets", chip("Calm")
    text = f"The VIX 'fear gauge' is {v:.1f}, which signals {mood}."
    if hy is not None and not hy.empty:
        text += (f" Riskier companies pay {float(hy.iloc[-1]):.1f} points more than the US government to borrow; "
                 "this gap widens when investors worry about defaults.")
    return {"text": text, "chip": c}


# --- Per-country summary ---------------------------------------------------------------------

def country_insights(country: str, s: dict[str, pd.Series], labels: dict[str, str]) -> dict:
    """`s` maps indicator key -> series (already in its published units)."""
    topics: dict[str, dict] = {}
    if "gdp" in s:
        topics["growth"] = growth(s["gdp"])
    if "cpi" in s:
        topics["inflation"] = inflation(s["cpi"], country)
    if "policy_rate" in s:
        topics["policy"] = policy(s["policy_rate"], s.get("cpi"), country)
    if "curve_2s10s" in s:
        topics["curve"] = curve(s["curve_2s10s"])
    if "equity" in s:
        topics["equity"] = equity(s["equity"], labels.get("equity", "stock index"))
    if "fx" in s and (fx := currency(s["fx"], country)):
        topics["fx"] = fx
    if (st := stress(s.get("vix"), s.get("hy_spread"))):
        topics["stress"] = st

    shorts = [t["short"] for k, t in topics.items() if k in ("growth", "inflation", "policy")]
    if country == "SG":
        shorts.append("MAS steering the currency rather than interest rates")
    headline = ""
    if shorts:
        first = shorts[0][0].upper() + shorts[0][1:]
        rest = shorts[1:]
        headline = first if not rest else f"{first}, " + (", ".join(rest[:-1]) + ", and " if len(rest) > 1 else "and ") + rest[-1]
        headline += "."
    for t in topics.values():
        t.pop("short", None)
        t.pop("direction", None)
    return {"headline": headline, "topics": topics}
