import pandas as pd
import pytest

from pipeline import insights as ins


def monthly(values, end="2026-10-01"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="MS"), dtype=float)


def quarterly(values, end="2026-07-01"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="QS"), dtype=float)


def daily(values, end="2026-12-09"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="D"), dtype=float)


# Growth ---------------------------------------------------------------------------------------

def test_growth_at_usual_pace():
    out = ins.growth(quarterly([2.0] * 40 + [2.2]))
    assert out["chip"]["label"] == "Usual pace"
    assert "2.2% larger in Q3 2026" in out["text"]


def test_growth_shrinking_is_serious():
    out = ins.growth(quarterly([2.0] * 40 + [-0.5]))
    assert out["chip"] == {"label": "Shrinking", "tone": "serious"}
    assert "smaller" in out["text"]


def test_growth_norm_ignores_pandemic_years():
    s = quarterly([2.0] * 40 + [2.1], end="2026-07-01")
    s[(s.index.year >= 2020) & (s.index.year <= 2021)] = -20.0
    assert ins.growth(s)["chip"]["label"] == "Usual pace"


# Inflation ------------------------------------------------------------------------------------

@pytest.mark.parametrize("latest,label,tone", [
    (2.2, "Near target", "good"),
    (3.6, "Above target", "warning"),
    (2.8, "Above target", "neutral"),
    (1.0, "Below target", "neutral"),
])
def test_inflation_vs_target(latest, label, tone):
    out = ins.inflation(monthly([2.0] * 24 + [latest]), "US")
    assert out["chip"] == {"label": label, "tone": tone}


def test_inflation_direction_uses_three_months():
    rising = ins.inflation(monthly([2.0] * 24 + [2.2, 2.4, 2.6]), "US")
    assert "rising" in rising["text"] and "2.0% three months before" in rising["text"]
    steady = ins.inflation(monthly([2.0] * 24 + [2.1, 2.1, 2.2]), "US")
    assert "steady" in steady["text"]


def test_inflation_without_target_uses_own_history():
    out = ins.inflation(monthly([1.0] * 120 + [3.0]), "SG")
    assert "10-year norm of 1.0%" in out["text"]
    assert out["chip"]["label"] == "Above its norm"


# Policy ---------------------------------------------------------------------------------------

def test_last_move_finds_most_recent_change():
    s = daily([5.0] * 100 + [4.75] * 100 + [5.0] * 50)
    when, size = ins.last_move(s)
    assert size == pytest.approx(0.25)
    assert when == s.index[200]


def test_policy_recent_hike_and_real_rate():
    rate = daily([3.0] * 400 + [3.25] * 30)
    out = ins.policy(rate, monthly([2.0] * 24), "US")
    assert out["chip"]["label"] == "Recently raised"
    assert "raised its interest rate by 25 basis points" in out["text"]
    assert "25 basis points higher than a year ago" in out["text"]
    assert "+1.2%" in out["text"] and "savers earn more" in out["text"]


def test_policy_on_hold():
    rate = daily([4.0] * 100 + [3.5] * 400)
    out = ins.policy(rate, monthly([4.0] * 24), "EA")
    assert out["chip"]["label"] == "On hold"
    assert "−0.5%" in out["text"] and "cheap in real terms" in out["text"]


# Curve, markets, FX -----------------------------------------------------------------------------

def test_inverted_curve_warns():
    assert ins.curve(daily([0.5, -0.2]))["chip"] == {"label": "Inverted", "tone": "warning"}
    assert ins.curve(daily([0.5, 0.3]))["chip"]["label"] == "Normal shape"


@pytest.mark.parametrize("last,label", [(99.5, "Near its high"), (95, "5% off its high"),
                                         (85, "Correction"), (70, "Bear market")])
def test_equity_drawdown_labels(last, label):
    s = daily([80.0] * 300 + [100.0] * 60 + [last])
    assert ins.equity(s, "Test Index")["chip"]["label"] == label


def test_currency_direction_respects_quote_convention():
    # USD/JPY up 10%: the yen weakened by about 9.1%.
    jp = ins.currency(daily([100.0] * 366 + [110.0]), "JP")
    assert "yen has weakened 9.1%" in jp["text"]
    # EUR/USD up 10%: the euro strengthened by 10%.
    ea = ins.currency(daily([1.0] * 366 + [1.1]), "EA")
    assert "euro has strengthened 10.0%" in ea["text"]
    assert ins.currency(daily([1.0] * 400), "US") is None


@pytest.mark.parametrize("vix,label", [(12, "Calm"), (20, "Normal"), (30, "Nervous"), (40, "High stress")])
def test_stress_levels(vix, label):
    assert ins.stress(daily([vix]), None)["chip"]["label"] == label


# Headline -------------------------------------------------------------------------------------

def test_headline_combines_growth_inflation_policy():
    s = {
        "gdp": quarterly([2.0] * 40 + [2.1]),
        "cpi": monthly([2.0] * 24 + [3.5, 3.8, 4.1]),
        "policy_rate": daily([3.5] * 500),
    }
    out = ins.country_insights("US", s, {})
    assert out["headline"] == ("Growth at its usual pace, inflation above target and rising, "
                               "and the Fed on hold.")
    assert set(out["topics"]) == {"growth", "inflation", "policy"}
    assert all("short" not in t for t in out["topics"].values())


def test_singapore_headline_mentions_currency_policy():
    out = ins.country_insights("SG", {"gdp": quarterly([4.0] * 40 + [4.1])}, {})
    assert "MAS steering the currency" in out["headline"]
