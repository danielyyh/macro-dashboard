"""Fetchers for each data source.

Each source has a pure ``parse_*`` function (text in, pandas Series out) that the tests
exercise with saved fixtures, and a thin fetch wrapper that does the HTTP call. Sources
that serve many countries in one request are downloaded once per run and cached.
"""
from __future__ import annotations

import io
import json
import os
import re
from functools import lru_cache
from urllib.parse import urlsplit

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import BIS_AREAS, HISTORY_START, OECD_AREAS

TIMEOUT = 30
USER_AGENT = "global-macro-dashboard-pipeline/1.0"


class SourceError(RuntimeError):
    """A download failed. The message never contains query strings (they can hold API keys)."""


def _session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=2, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = USER_AGENT
    return s


SESSION = _session()

# Hosts that stopped responding during this run. Once a host times out, later requests to it
# fail immediately instead of each waiting out its own timeouts and retries.
_down_hosts: set[str] = set()


def _redact(text: str) -> str:
    return re.sub(r"(api_key=)[^&\s'\"]+", r"\1***", text)


def _get(url: str, **params) -> str:
    host = urlsplit(url).netloc
    if host in _down_hosts:
        raise SourceError(f"{host} did not respond earlier in this run; skipped")
    try:
        r = SESSION.get(url, params=params or None, timeout=TIMEOUT)
    except (requests.ConnectionError, requests.Timeout) as e:
        _down_hosts.add(host)
        raise SourceError(f"{host} did not respond ({type(e).__name__})") from None
    except requests.RequestException as e:   # e.g. retries exhausted on HTTP 5xx
        raise SourceError(f"{host} request failed ({type(e).__name__})") from None
    if not r.ok:
        raise SourceError(f"{host} returned HTTP {r.status_code}: {_redact(r.text[:200])}")
    return r.text


def _clean(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").dropna()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s.index.name = "date"
    return s.astype(float)


def quarter_start(label: str) -> pd.Timestamp:
    """'2026-Q3', '2026Q3' or '2026 3Q' -> 2026-07-01."""
    t = label.replace(" ", "").replace("-", "").upper()
    if t.endswith("Q"):          # SingStat style: 20263Q
        year, q = t[:4], t[4]
    else:                         # 2026Q3
        year, q = t[:4], t[-1]
    return pd.Period(f"{year}Q{q}", freq="Q").start_time


# --- FRED ------------------------------------------------------------------------------

def parse_fred_csv(text: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(text))
    date_col, value_col = df.columns[0], df.columns[1]
    s = pd.Series(df[value_col].values, index=pd.to_datetime(df[date_col]))
    return _clean(s)


def parse_fred_api_json(text: str) -> pd.Series:
    obs = json.loads(text)["observations"]
    s = pd.Series([o["value"] for o in obs], index=pd.to_datetime([o["date"] for o in obs]))
    return _clean(s)


def fred(code: str) -> pd.Series:
    """Uses the official FRED API when FRED_API_KEY is set (needed on cloud servers, which
    FRED's public download link does not serve), otherwise the keyless CSV download."""
    key = os.environ.get("FRED_API_KEY")
    if key:
        text = _get("https://api.stlouisfed.org/fred/series/observations", series_id=code,
                    api_key=key, file_type="json", observation_start=HISTORY_START)
        return parse_fred_api_json(text)
    text = _get("https://fred.stlouisfed.org/graph/fredgraph.csv", id=code, cosd=HISTORY_START)
    return parse_fred_csv(text)


# --- BIS -------------------------------------------------------------------------------

def parse_bis_csv(text: str) -> dict[str, pd.Series]:
    df = pd.read_csv(io.StringIO(text))
    out = {}
    for area, g in df.groupby("REF_AREA"):
        out[area] = _clean(pd.Series(g["OBS_VALUE"].values, index=pd.to_datetime(g["TIME_PERIOD"])))
    return out


@lru_cache(maxsize=None)
def _bis_flow(flow: str, key: str) -> dict[str, pd.Series]:
    text = _get(f"https://stats.bis.org/api/v1/data/{flow}/{key}/all",
                startPeriod=HISTORY_START, detail="dataonly", format="csv")
    return parse_bis_csv(text)


def _bis_areas() -> str:
    return "+".join(BIS_AREAS.values())


def bis_cpi(area: str) -> pd.Series:
    """Consumer prices, year-on-year % change (BIS unit code 771)."""
    return _bis_flow("WS_LONG_CPI", f"M.{_bis_areas()}.771")[area]


def bis_policy(area: str) -> pd.Series:
    """Central bank policy rate, daily."""
    areas = "+".join(a for a in BIS_AREAS.values() if a != "SG")
    return _bis_flow("WS_CBPOL", f"D.{areas}")[area]


# --- OECD ------------------------------------------------------------------------------

def parse_oecd_csv(text: str) -> dict[str, pd.Series]:
    df = pd.read_csv(io.StringIO(text))
    out = {}
    for area, g in df.groupby("REF_AREA"):
        idx = [quarter_start(p) for p in g["TIME_PERIOD"]]
        out[area] = _clean(pd.Series(g["OBS_VALUE"].values, index=idx))
    return out


@lru_cache(maxsize=None)
def _oecd_gdp_all() -> dict[str, pd.Series]:
    areas = "+".join(OECD_AREAS.values())
    # Real GDP (chain-linked volumes), growth on the same quarter of the previous year.
    url = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,"
           f"/Q..{areas}.S1..B1GQ......GY.")
    text = _get(url, startPeriod="2000-Q1", dimensionAtObservation="AllDimensions", format="csvfile")
    return parse_oecd_csv(text)


def oecd_gdp(area: str) -> pd.Series:
    return _oecd_gdp_all()[area]


# --- Eurostat --------------------------------------------------------------------------

def parse_eurostat_json(text: str) -> pd.Series:
    d = json.loads(text)
    positions = d["dimension"]["time"]["category"]["index"]   # {"2026-Q3": 5, ...}
    by_position = {v: k for k, v in positions.items()}
    s = pd.Series({quarter_start(by_position[int(i)]): v for i, v in d["value"].items()})
    return _clean(s)


def eurostat_gdp(geo: str) -> pd.Series:
    text = _get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/namq_10_gdp",
                geo=geo, unit="CLV_PCH_SM", s_adj="SCA", na_item="B1GQ", sinceTimePeriod="2000-Q1")
    return parse_eurostat_json(text)


# --- SingStat --------------------------------------------------------------------------

def parse_singstat_json(text: str) -> pd.Series:
    rows = json.loads(text)["Data"]["row"]
    real = next(r for r in rows if r["rowText"].startswith("GDP In Chained"))
    s = pd.Series({quarter_start(c["key"]): c["value"] for c in real["columns"]})
    s = _clean(s)
    return s[s.index >= HISTORY_START]


def singstat_gdp(table: str) -> pd.Series:
    return parse_singstat_json(_get(f"https://tablebuilder.singstat.gov.sg/api/table/tabledata/{table}"))


# --- Yahoo Finance (market prices) -----------------------------------------------------

_yahoo_cache: dict[str, pd.Series] = {}


def prefetch_yahoo(tickers: list[str]) -> None:
    """Download all tickers in one batch; individual lookups then hit the cache.

    Sequential (threads=False): yfinance's threaded mode shares a SQLite cache that can
    fail with 'database is locked'. Any ticker still missing is retried once on its own.
    """
    _yahoo_batch(tickers)
    for t in tickers:
        if t not in _yahoo_cache:
            _yahoo_batch([t])


def _yahoo_batch(tickers: list[str]) -> None:
    import yfinance as yf

    df = yf.download(tickers, start=HISTORY_START, interval="1d", auto_adjust=False,
                     progress=False, group_by="ticker", threads=False)
    for t in tickers:
        try:
            if isinstance(df.columns, pd.MultiIndex):
                close = df[t]["Close"]
            else:  # older yfinance flattens a single-ticker download
                close = df["Close"]
        except KeyError:
            continue
        if isinstance(close, pd.DataFrame):
            close = close.iloc[:, 0]
        s = _clean(close)
        s.index = pd.DatetimeIndex(s.index).tz_localize(None)
        if not s.empty:
            _yahoo_cache[t] = s


def yahoo(ticker: str) -> pd.Series:
    if ticker not in _yahoo_cache:
        _yahoo_batch([ticker])
    if ticker not in _yahoo_cache:
        raise ValueError(f"Yahoo Finance returned no data for {ticker}")
    return _yahoo_cache[ticker]


FETCHERS = {
    "fred": fred,
    "bis_cpi": bis_cpi,
    "bis_policy": bis_policy,
    "oecd_gdp": oecd_gdp,
    "eurostat_gdp": eurostat_gdp,
    "singstat_gdp": singstat_gdp,
    "yahoo": yahoo,
}


def fetch(source: str, code: str) -> pd.Series:
    return FETCHERS[source](code)
