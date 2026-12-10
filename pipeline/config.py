"""What the dashboard tracks: countries, indicators and where each one comes from.

Every number on the site is defined here once, with its source, frequency and
the unit its changes are quoted in, so the frontend never has to guess.
"""
from __future__ import annotations

from dataclasses import dataclass

# How a change between two observations is expressed.
#   "pp"  - percentage points (growth, inflation, unemployment)
#   "bp"  - basis points (interest rates, yields, spreads)
#   "pct" - percent change (index levels, exchange rates)
#   "pts" - absolute points (volatility indices)
CHANGE_UNITS = ("pp", "bp", "pct", "pts")


@dataclass(frozen=True)
class Indicator:
    country: str          # dashboard country code, e.g. "US"
    key: str              # indicator key shared across countries, e.g. "cpi"
    label: str            # label shown on the site
    source: str           # fetcher name in pipeline.sources
    code: str             # series code at the source
    frequency: str        # "D", "M" or "Q"
    unit: str             # "%", "index" or "fx"
    change: str           # one of CHANGE_UNITS
    transform: str | None = None  # "yoy": convert an index level to a year-on-year % rate
    note: str | None = None

    @property
    def id(self) -> str:
        return f"{self.country}.{self.key}"

    def __post_init__(self) -> None:
        if self.change not in CHANGE_UNITS:
            raise ValueError(f"{self.id}: unknown change unit {self.change!r}")
        if self.frequency not in ("D", "M", "Q"):
            raise ValueError(f"{self.id}: unknown frequency {self.frequency!r}")


COUNTRIES: dict[str, dict] = {
    "US": {"name": "United States", "currency": "USD", "central_bank": "Federal Reserve"},
    "EA": {"name": "Euro area", "currency": "EUR", "central_bank": "European Central Bank"},
    "GB": {"name": "United Kingdom", "currency": "GBP", "central_bank": "Bank of England"},
    "JP": {"name": "Japan", "currency": "JPY", "central_bank": "Bank of Japan"},
    "SG": {"name": "Singapore", "currency": "SGD", "central_bank": "Monetary Authority of Singapore"},
    "CN": {"name": "China", "currency": "CNY", "central_bank": "People's Bank of China"},
}

# Codes each source uses for our countries.
BIS_AREAS = {"US": "US", "EA": "XM", "GB": "GB", "JP": "JP", "SG": "SG", "CN": "CN"}
OECD_AREAS = {"US": "USA", "GB": "GBR", "JP": "JPN", "CN": "CHN"}

SOURCES = {
    "fred": {"name": "FRED, Federal Reserve Bank of St. Louis", "url": "https://fred.stlouisfed.org"},
    "bis_cpi": {"name": "Bank for International Settlements", "url": "https://data.bis.org/topics/CPI"},
    "bis_policy": {"name": "Bank for International Settlements", "url": "https://data.bis.org/topics/CBPOL"},
    "oecd_gdp": {"name": "OECD Quarterly National Accounts", "url": "https://data-explorer.oecd.org"},
    "eurostat_gdp": {"name": "Eurostat", "url": "https://ec.europa.eu/eurostat"},
    "singstat_gdp": {"name": "Singapore Department of Statistics", "url": "https://tablebuilder.singstat.gov.sg"},
    "yahoo": {"name": "Yahoo Finance", "url": "https://finance.yahoo.com"},
}


def _core(country: str, *, gdp: tuple[str, str], ten_year: str | None, equity: tuple[str, str],
          fx: tuple[str, str] | None, ten_year_note: str | None = None) -> list[Indicator]:
    """The indicators every country gets (where a source exists)."""
    c = country
    # US CPI comes straight from FRED, which publishes it about a month before BIS does.
    cpi = (Indicator(c, "cpi", "CPI inflation (YoY)", "fred", "CPIAUCSL", "M", "%", "pp", transform="yoy")
           if c == "US" else
           Indicator(c, "cpi", "CPI inflation (YoY)", "bis_cpi", BIS_AREAS[c], "M", "%", "pp"))
    out = [Indicator(c, "gdp", "Real GDP growth (YoY)", gdp[0], gdp[1], "Q", "%", "pp"), cpi]
    if c != "SG":
        out.append(Indicator(c, "policy_rate", "Policy rate", "bis_policy", BIS_AREAS[c], "D", "%", "bp",
                             note="Midpoint of the Fed funds target range" if c == "US" else None))
    if ten_year:
        out.append(Indicator(c, "ten_year", "10-year government bond yield", "fred", ten_year,
                             "D" if ten_year.startswith("DGS") else "M", "%", "bp", note=ten_year_note))
    out.append(Indicator(c, "equity", equity[1], "yahoo", equity[0], "D", "index", "pct"))
    if fx:
        out.append(Indicator(c, "fx", fx[1], "yahoo", fx[0], "D", "fx", "pct"))
    return out


INDICATORS: list[Indicator] = [
    *_core("US", gdp=("oecd_gdp", "USA"), ten_year="DGS10", equity=("^GSPC", "S&P 500"), fx=None),
    *_core("EA", gdp=("eurostat_gdp", "EA20"), ten_year="IRLTLT01DEM156N", equity=("^STOXX50E", "Euro Stoxx 50"),
           fx=("EURUSD=X", "EUR/USD"), ten_year_note="German Bund, the euro area benchmark"),
    *_core("GB", gdp=("oecd_gdp", "GBR"), ten_year="IRLTLT01GBM156N", equity=("^FTSE", "FTSE 100"),
           fx=("GBPUSD=X", "GBP/USD")),
    *_core("JP", gdp=("oecd_gdp", "JPN"), ten_year="IRLTLT01JPM156N", equity=("^N225", "Nikkei 225"),
           fx=("USDJPY=X", "USD/JPY")),
    *_core("SG", gdp=("singstat_gdp", "M015631"), ten_year=None, equity=("^STI", "Straits Times Index"),
           fx=("USDSGD=X", "USD/SGD")),
    *_core("CN", gdp=("oecd_gdp", "CHN"), ten_year=None, equity=("000001.SS", "Shanghai Composite"),
           fx=("USDCNY=X", "USD/CNY")),
    # US-only depth: labour market, the Fed's preferred inflation gauge, curve and risk.
    Indicator("US", "unemployment", "Unemployment rate", "fred", "UNRATE", "M", "%", "pp"),
    Indicator("US", "core_pce", "Core PCE inflation (YoY)", "fred", "PCEPILFE", "M", "%", "pp", transform="yoy"),
    Indicator("US", "curve_2s10s", "2s10s yield curve spread", "fred", "T10Y2Y", "D", "%", "bp",
              note="10-year minus 2-year Treasury yield; below zero means the curve is inverted"),
    Indicator("US", "hy_spread", "High-yield credit spread", "fred", "BAMLH0A0HYM2", "D", "%", "bp"),
    Indicator("US", "vix", "VIX volatility index", "fred", "VIXCLS", "D", "index", "pts"),
]

COUNTRY_NOTES = {
    "SG": "MAS steers the Singapore dollar's trade-weighted exchange rate (S$NEER) instead of setting an "
          "interest rate, so Singapore has no policy rate.",
}

# US Treasury curve, shortest to longest maturity.
US_CURVE = [
    ("1M", "DGS1MO"), ("3M", "DGS3MO"), ("6M", "DGS6MO"), ("1Y", "DGS1"), ("2Y", "DGS2"),
    ("3Y", "DGS3"), ("5Y", "DGS5"), ("7Y", "DGS7"), ("10Y", "DGS10"), ("20Y", "DGS20"), ("30Y", "DGS30"),
]

# NBER recession indicator, used to shade US charts.
US_RECESSIONS = "USREC"

HISTORY_START = "2000-01-01"

# An observation older than this (in days) is flagged as stale. Dates are the start of the
# period, and agencies publish weeks after it ends, so monthly/quarterly limits are generous.
STALE_AFTER_DAYS = {"D": 10, "M": 110, "Q": 230}
