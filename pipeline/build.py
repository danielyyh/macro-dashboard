"""Fetch every indicator, check it, and write the JSON files the website reads.

    python -m pipeline.build --out site/data

Writes:
    snapshot.json        latest value and changes for every indicator, by country
    series/<CC>.json     full history per country, for charts
    us_curve.json        US Treasury yield curve today, 1 month ago and 1 year ago
    manifest.json        run time and the status of every series (ok / stale / error)

One failing source never stops the run; it is recorded in the manifest. The run exits
with an error only if too many series fail, so a broken day is never published.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import insights, sources, transforms, validate
from .config import COUNTRIES, COUNTRY_NOTES, INDICATORS, SOURCES, US_CURVE, US_RECESSIONS, Indicator

log = logging.getLogger("pipeline")

MAX_ERROR_SHARE = 0.25


def _round(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(float(x), nd)


def _points(s: pd.Series) -> list[list]:
    return [[d.strftime("%Y-%m-%d"), _round(v)] for d, v in s.items()]


def load(ind: Indicator) -> pd.Series:
    s = sources.fetch(ind.source, ind.code)
    if ind.transform == "yoy":
        s = transforms.to_yoy(s, ind.frequency)
    return s


def build_indicator(ind: Indicator, today: pd.Timestamp) -> tuple[dict | None, dict | None, dict, pd.Series | None]:
    """Returns (snapshot entry, series entry, manifest entry, the checked series)."""
    status = {"id": ind.id, "source": ind.source, "code": ind.code}
    try:
        s = load(ind)
        errors, warnings = validate.check(s, ind, today)
    except Exception as e:  # one bad source must not take down the run
        log.error("%s failed: %s", ind.id, e)
        log.debug(traceback.format_exc())
        return None, None, {**status, "status": "error", "messages": [f"{type(e).__name__}: {e}"]}, None

    if errors:
        log.error("%s rejected: %s", ind.id, "; ".join(errors))
        return None, None, {**status, "status": "error", "messages": errors}, None

    stale = validate.is_stale(s, ind.frequency, today)
    meta = {
        "label": ind.label,
        "unit": ind.unit,
        "change_unit": ind.change,
        "frequency": ind.frequency,
        "source": SOURCES[ind.source]["name"],
        "source_url": SOURCES[ind.source]["url"],
        "note": ind.note,
    }
    snap = {**meta, **transforms.snapshot(s, ind.frequency, ind.change), "stale": stale}
    for k in ("value", "change", "change_1y"):
        snap[k] = _round(snap[k])
    if snap["previous"]:
        snap["previous"]["value"] = _round(snap["previous"]["value"])
    series = {**meta, "points": _points(transforms.compact(s, ind.frequency))}
    entry = {**status, "status": "stale" if stale else "ok", "latest": snap["date"],
             "observations": len(s), "messages": warnings}
    log.info("%-18s %-6s latest %s  %s", ind.id, entry["status"], snap["date"], snap["value"])
    return snap, series, entry, s


def build_us_curve(today: pd.Timestamp) -> dict:
    tenors = {label: sources.fred(code) for label, code in US_CURVE}
    frame = pd.DataFrame(tenors).dropna(how="any")
    latest = frame.index[-1]

    def row_at(when: pd.Timestamp) -> dict:
        sub = frame[frame.index <= when]
        d = sub.index[-1]
        return {"date": d.strftime("%Y-%m-%d"), "yields": {k: _round(v) for k, v in sub.iloc[-1].items()}}

    return {
        "tenors": [label for label, _ in US_CURVE],
        "curves": {
            "latest": row_at(latest),
            "1m_ago": row_at(latest - pd.DateOffset(months=1)),
            "1y_ago": row_at(latest - pd.DateOffset(years=1)),
        },
        "source": SOURCES["fred"]["name"],
    }


def recession_periods(s: pd.Series) -> list[list[str]]:
    """Turn a 0/1 monthly recession flag into [start, end] date ranges."""
    periods, start = [], None
    for d, v in s.items():
        if v >= 1 and start is None:
            start = d
        elif v < 1 and start is not None:
            periods.append([start.strftime("%Y-%m-%d"), (d - pd.Timedelta(days=1)).strftime("%Y-%m-%d")])
            start = None
    if start is not None:
        periods.append([start.strftime("%Y-%m-%d"), None])
    return periods


def run(out: Path, today: pd.Timestamp | None = None) -> int:
    today = today or pd.Timestamp.now(tz="UTC").tz_localize(None)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    sources.prefetch_yahoo(sorted({i.code for i in INDICATORS if i.source == "yahoo"}))

    snapshot = {cc: {**info, "note": COUNTRY_NOTES.get(cc), "inflation_target": insights.INFLATION_TARGETS.get(cc),
                     "indicators": {}} for cc, info in COUNTRIES.items()}
    series: dict[str, dict] = {cc: {} for cc in COUNTRIES}
    manifest_entries = []
    checked: dict[str, dict[str, pd.Series]] = {cc: {} for cc in COUNTRIES}
    for ind in INDICATORS:
        snap, ser, entry, s = build_indicator(ind, today)
        manifest_entries.append(entry)
        if snap:
            snapshot[ind.country]["indicators"][ind.key] = snap
            series[ind.country][ind.key] = ser
            checked[ind.country][ind.key] = s

    for cc in COUNTRIES:
        labels = {k: v["label"] for k, v in snapshot[cc]["indicators"].items()}
        try:
            snapshot[cc]["insights"] = insights.country_insights(cc, checked[cc], labels)
        except Exception as e:  # a wording rule must never block the data
            log.error("%s insights failed: %s", cc, e)
            snapshot[cc]["insights"] = None

    extras = {}
    for name, fn in (("us_curve", lambda: build_us_curve(today)),
                     ("us_recessions", lambda: recession_periods(sources.fred(US_RECESSIONS)))):
        try:
            extras[name] = fn()
            manifest_entries.append({"id": name, "source": "fred", "status": "ok", "messages": []})
        except Exception as e:
            log.error("%s failed: %s", name, e)
            manifest_entries.append({"id": name, "source": "fred", "status": "error",
                                     "messages": [f"{type(e).__name__}: {e}"]})

    errors = [e for e in manifest_entries if e["status"] == "error"]
    stale = [e for e in manifest_entries if e["status"] == "stale"]
    error_share = len(errors) / len(manifest_entries)

    out.mkdir(parents=True, exist_ok=True)
    (out / "series").mkdir(exist_ok=True)
    _write(out / "snapshot.json", {"generated_at": generated_at, "countries": snapshot})
    for cc, data in series.items():
        _write(out / "series" / f"{cc}.json",
               {"generated_at": generated_at, "country": cc,
                "recessions": extras.get("us_recessions") if cc == "US" else None, "indicators": data})
    if "us_curve" in extras:
        _write(out / "us_curve.json", {"generated_at": generated_at, **extras["us_curve"]})
    _write(out / "manifest.json", {
        "generated_at": generated_at,
        "summary": {"total": len(manifest_entries), "ok": len(manifest_entries) - len(errors) - len(stale),
                    "stale": len(stale), "error": len(errors)},
        "series": manifest_entries,
    })

    log.info("Done: %d series, %d stale, %d failed -> %s", len(manifest_entries), len(stale), len(errors), out)
    if error_share > MAX_ERROR_SHARE:
        log.error("%.0f%% of series failed (limit %.0f%%); not safe to publish",
                  error_share * 100, MAX_ERROR_SHARE * 100)
        return 1
    return 0


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("site/data"), help="output folder (default: site/data)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)-7s %(message)s")
    # urllib3's retry warnings print full URLs, which can include an API key.
    for noisy in ("yfinance", "urllib3", "peewee"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    return run(args.out)


if __name__ == "__main__":
    sys.exit(main())
