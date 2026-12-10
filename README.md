# Global Macro Monitor

**Live site: [danielyyh.github.io/macro-dashboard](https://danielyyh.github.io/macro-dashboard/)**

A daily dashboard of the six economies that matter most to an Asia-based investor: the US, the euro area, the UK, Japan, Singapore and China. For each one it answers four questions in plain English:
1. Is the economy growing?
2. Are prices rising too fast?
3. What is the central bank doing?
4. How are markets doing?

Each answer comes with the data behind it.

![The dashboard, showing a plain-English summary of the US economy and four key numbers](docs/dashboard.png)

## What it does

- **Explains, not just plots.** Each economy opens with a one-sentence summary, such as *"Growth at its usual pace, inflation above target and rising, and the Fed recently raised rates."* Each section then compares the latest number with a sensible yardstick: the central bank's 2% target, the country's own 10-year norm, or the stock market's 52-week high.
- **Uses official sources.** Data comes from FRED (St. Louis Fed), the Bank for International Settlements, the OECD, Eurostat and Singapore's Department of Statistics. Daily market prices come from Yahoo Finance.
- **Updates itself.** A scheduled job rebuilds the data at 6:30am Singapore time every weekday and republishes the site. There is no server to maintain and nothing to pay for.
- **Can be checked.** The [How it works](https://danielyyh.github.io/macro-dashboard/how-it-works.html) page shows the live status of all 39 data series from the latest run.

![The inflation section in dark mode, with a 2% target line on the chart](docs/section-dark.png)

## How it works

```
 GitHub Actions (6:30am SGT, weekdays)
   │
   ├─ 1. Collect    pipeline/sources.py      FRED, BIS, OECD, Eurostat, SingStat, Yahoo Finance
   ├─ 2. Check      pipeline/validate.py     impossible values, missing history, future dates, staleness
   ├─ 3. Interpret  pipeline/insights.py     documented rules → plain-English sentences
   ├─ 4. Build      pipeline/build.py        small JSON files: snapshot, per-country series, manifest
   │
   └─ Deploy        GitHub Pages             static HTML/CSS/JS reads the JSON in the browser
```

- **Pre-computed, not live.** The [first version](https://github.com/danielyyh/macro-dashboard/tree/9aa16ac) was a Dash app on Render. It downloaded 25 years of data on every dropdown change and took about a minute to wake up. Now the work is done once a day ahead of time, so every visit loads instantly.
- **Fails safely.** One broken source is recorded and left out; the rest still publish. A source that stops responding is skipped quickly instead of stalling the run. If more than a quarter of series fail, the deploy is skipped and yesterday's site stays up.
- **Units as markets quote them.** Rate changes are shown in basis points, growth and inflation changes in percentage points, and price changes in percent.
- **Interpretation is rules, not a black box.** Every sentence on the site can be traced to a number and a threshold in [`insights.py`](pipeline/insights.py). For example, inflation within 0.5 points of target counts as "near target". Each rule has tests.
- **Accessible charts with no chart library.** The charts are hand-written SVG. Each one can be read with the keyboard and has a data table and a CSV download. Colours are checked for colour-blind readers, status labels always pair colour with an icon and text, and light and dark themes are designed separately. The whole site is under 100 KB.

<img src="docs/phone.png" alt="The Singapore page on a phone" width="320">

## Tech

- **Pipeline:** Python 3.12, pandas, requests, yfinance.
- **Tests:** pytest (69 tests covering parsers, unit maths, validation, the insight rules and an end-to-end build).
- **Automation:** GitHub Actions runs the tests on every push, then the daily data build and the GitHub Pages deploy.
- **Website:** vanilla JavaScript ES modules and hand-written SVG charts. No frameworks and no build step.

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
python -m pipeline.build --out site/data
python -m http.server 8080 --directory site
```

Then open http://localhost:8080.

Locally, FRED data comes from its keyless download. On GitHub's servers that endpoint isn't available, so the workflow uses the official FRED API with a free key stored as the `FRED_API_KEY` repository secret.

## Project layout

```
pipeline/   config.py (what to fetch) · sources.py · transforms.py · validate.py · insights.py · build.py
site/       index.html · how-it-works.html · styles.css · js/ (app, charts, format, ui, how)
tests/      one test file per pipeline module
.github/    workflows/data.yml: test → build data → deploy
```

---

For information only, not investment advice.
