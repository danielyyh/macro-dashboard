// Global Macro Monitor: loads the pipeline's JSON and renders the dashboard.
// Layout: a plain-English summary up top, then one section per question an investor asks.

import { hideTooltip, timeChart } from "./charts.js";
import { formatChange, formatUpdated, formatValue, parseDate, periodLabel } from "./format.js";
import { $, el, getJSON, segmented, setupTheme, chipEl, staleEl } from "./ui.js";

const COUNTRY_ORDER = ["US", "EA", "GB", "JP", "SG", "CN"];
const COUNTRY_SHORT = { US: "US", EA: "Euro area", GB: "UK", JP: "Japan", SG: "Singapore", CN: "China" };
const RANGES = [["1Y", 1], ["5Y", 5], ["10Y", 10], ["Max", null]];
const DEFAULT = { country: "US", range: "5Y" };
const COLORS = ["var(--series-1)", "var(--series-2)"];
const FREQ_WORD = { D: "daily", M: "monthly", Q: "quarterly" };

// Plain-language names for each indicator.
const LABEL = {
  gdp: "Economic growth (GDP)",
  cpi: "Inflation (CPI)",
  core_pce: "Core inflation (PCE)",
  unemployment: "Unemployment rate",
  policy_rate: "Central bank interest rate",
  ten_year: "10-year government bond yield",
  curve_2s10s: "Yield curve (10-year minus 2-year)",
  vix: "VIX “fear gauge”",
  hy_spread: "High-yield credit spread",
};
const SERIES_NAME = { cpi: "CPI", core_pce: "Core PCE", policy_rate: "Central bank rate", ten_year: "10-year yield" };

// Which plain-English insight supplies the chip for each indicator.
const CHIP_FROM = { gdp: "growth", cpi: "inflation", policy_rate: "policy", curve_2s10s: "curve", equity: "equity",
  fx: "fx", vix: "stress" };

const FX_NOTES = {
  EA: "US dollars per euro: up means a stronger euro",
  GB: "US dollars per pound: up means a stronger pound",
  JP: "Yen per US dollar: up means a weaker yen",
  SG: "Singapore dollars per US dollar: up means a weaker Singapore dollar",
  CN: "Yuan per US dollar: up means a weaker yuan",
};

const TOPICS = [
  {
    id: "growth", question: "Is the economy growing?", insights: ["growth"], stats: ["gdp", "unemployment"],
    charts: [
      { id: "gdp", kind: "bar", keys: ["gdp"], title: "Economic growth", sub: "Real GDP, % change on a year earlier" },
      { id: "unemployment", keys: ["unemployment"], title: "Unemployment rate", sub: "% of people who want a job but can't find one" },
    ],
    explain: [
      { term: "What is GDP?", text: "Gross domestic product is the value of everything an economy produces. We show how much bigger (or smaller) it is than a year earlier, after stripping out price rises." },
      { term: "Why investors care", text: "Faster growth usually means rising sales, profits and jobs. When GDP shrinks for two quarters in a row, people often call it a recession, and stocks tend to struggle." },
      { key: "unemployment", term: "Unemployment", text: "The share of people looking for work who can't find it. A rising rate is often an early sign the economy is cooling." },
    ],
  },
  {
    id: "inflation", question: "Are prices rising too fast?", insights: ["inflation"], stats: ["cpi", "core_pce"],
    charts: [
      { id: "inflation", keys: ["cpi", "core_pce"], title: "Inflation", sub: "% change in prices on a year earlier", target: true },
    ],
    explain: [
      { term: "What is inflation?", text: "How fast prices are rising, measured with the consumer price index (CPI): the cost of a typical basket of goods and services, compared with a year earlier." },
      { term: "Why investors care", text: "High inflation eats into the value of cash and pushes central banks to raise interest rates, which tends to weigh on both stock and bond prices. Most central banks aim for about 2%." },
      { key: "core_pce", term: "Core PCE", text: "A measure that leaves out volatile food and energy prices. It is the Federal Reserve's preferred gauge of underlying inflation." },
    ],
  },
  {
    id: "rates", question: "What is the central bank doing?", insights: ["policy", "curve"],
    stats: ["policy_rate", "ten_year", "curve_2s10s"],
    charts: [
      { id: "rates", keys: ["policy_rate", "ten_year"], title: "Interest rates", sub: "%" },
      { id: "curve", keys: ["curve_2s10s"], zero: true, title: "Yield curve", sub: "10-year minus 2-year Treasury yield, %. Below zero means “inverted”" },
    ],
    explain: [
      { key: "policy_rate", term: "Central bank interest rate", text: "The rate a central bank sets to steer the economy. Raising it makes loans and mortgages more expensive, which cools spending and inflation. Cutting it does the opposite." },
      { key: "ten_year", term: "10-year bond yield", text: "The interest investors demand to lend to the government for ten years. It reflects where they expect inflation and interest rates to go, and it sets the tone for mortgage and corporate borrowing costs." },
      { key: "curve_2s10s", term: "Yield curve", text: "Normally, lending for longer pays more. When 2-year yields rise above 10-year yields the curve is “inverted”: markets expect rates to fall, and this has come before most US recessions." },
      { term: "Basis points (bp)", text: "One basis point is a hundredth of a percentage point, so a 25 bp rate rise takes 4.00% to 4.25%." },
    ],
  },
  {
    id: "markets", question: "How are markets doing?", insights: ["equity", "fx", "stress"],
    stats: ["equity", "fx", "vix", "hy_spread"],
    charts: [
      { id: "equity", keys: ["equity"], title: (m) => m.equity.label, sub: "Index level, daily close" },
      { id: "fx", keys: ["fx"], title: (m) => `${m.fx.label} exchange rate`, sub: (m, cc) => FX_NOTES[cc] || "" },
      { id: "vix", keys: ["vix"], title: "VIX “fear gauge”", sub: "Expected S&P 500 swings over the next 30 days" },
      { id: "hy", keys: ["hy_spread"], title: "High-yield credit spread", sub: "Extra yield riskier US companies pay over the government, %" },
    ],
    explain: [
      { key: "equity", term: "Stock index", text: "Tracks the share prices of a country's biggest listed companies. A fall of 10% from a recent high is called a correction; 20% or more is a bear market." },
      { key: "fx", term: "Exchange rate", text: "A stronger currency makes imports cheaper and overseas holidays more affordable, but makes exports less competitive and shrinks the value of foreign earnings." },
      { key: "vix", term: "VIX", text: "Measures how much traders expect US stocks to swing. Below 15 is calm, above 25 signals nervousness, and above 35 is usually a sell-off." },
      { key: "hy_spread", term: "High-yield spread", text: "The extra interest riskier companies must pay to borrow. It widens when investors fear defaults, often before trouble shows up elsewhere." },
    ],
  },
];

const KEY_STATS = [
  { key: "gdp", label: "Growth" },
  { key: "cpi", label: "Inflation" },
  { key: "policy_rate", label: "Interest rate", fallback: { key: "fx", label: "Currency" } },
  { key: "equity", label: "Stocks" },
];

const state = { country: DEFAULT.country, range: DEFAULT.range, snapshot: null, series: {}, charts: [] };

// --- Data --------------------------------------------------------------------------------

async function loadSeries(cc) {
  if (!state.series[cc]) {
    const raw = await getJSON(`series/${cc}.json`);
    const indicators = {};
    for (const [key, s] of Object.entries(raw.indicators)) {
      indicators[key] = { ...s, points: s.points.map(([d, v]) => [parseDate(d), v]) };
    }
    const recessions = (raw.recessions || []).map(([a, b]) => [parseDate(a), b ? parseDate(b) : null]);
    state.series[cc] = { indicators, recessions };
  }
  return state.series[cc];
}

// --- URL state ---------------------------------------------------------------------------

function readURL() {
  const p = new URLSearchParams(location.search);
  const c = (p.get("c") || "").toUpperCase();
  if (COUNTRY_ORDER.includes(c)) state.country = c;
  const r = RANGES.find(([label]) => label.toLowerCase() === (p.get("r") || "").toLowerCase());
  if (r) state.range = r[0];
}

function writeURL() {
  const p = new URLSearchParams();
  if (state.country !== DEFAULT.country) p.set("c", state.country);
  if (state.range !== DEFAULT.range) p.set("r", state.range.toLowerCase());
  const q = p.toString();
  history.replaceState(null, "", (q ? `?${q}` : location.pathname) + location.hash);
}

function renderControls() {
  segmented($("country-picker"), COUNTRY_ORDER.map((c) => [c, COUNTRY_SHORT[c]]), state.country, (c) => {
    if (c === state.country) return;
    state.country = c;
    update();
  });
  segmented($("range-picker"), RANGES.map(([l]) => [l, l]), state.range, (r) => {
    if (r === state.range) return;
    state.range = r;
    renderControls();
    writeURL();
    drawCharts();
  });
}

// --- Changes -----------------------------------------------------------------------------

function valueAtOrBefore(points, t) {
  for (let i = points.length - 1; i >= 0; i--) if (points[i][0] <= t) return points[i];
  return null;
}

function changeBetween(a, b, unit) {
  if (a == null || b == null) return null;
  if (unit === "bp") return (b - a) * 100;
  if (unit === "pct") return a === 0 ? null : (b / a - 1) * 100;
  return b - a;
}

function monthsBefore(t, months) {
  const d = new Date(t);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - months, d.getUTCDate());
}

/** The changes worth showing under a figure, as [value, label] pairs. */
function changesFor(key, snap, points) {
  const out = [];
  if (key === "policy_rate" && points) {
    for (let i = points.length - 1; i > 0; i--) {
      if (points[i][1] !== points[i - 1][1]) {
        out.push([formatChange((points[i][1] - points[i - 1][1]) * 100, "bp"), `last move, ${periodLabel(points[i][0], "M")}`]);
        break;
      }
    }
  } else if (snap.frequency === "D" && points) {
    // Daily moves are noise for most readers; a month is a more useful window.
    const last = points.at(-1);
    const ago = valueAtOrBefore(points, monthsBefore(last[0], 1));
    out.push([formatChange(changeBetween(ago?.[1], last[1], snap.change_unit), snap.change_unit), "over 1 month"]);
  } else if (snap.previous) {
    out.push([formatChange(snap.change, snap.change_unit), `vs ${periodLabel(parseDate(snap.previous.date), snap.frequency)}`]);
  }
  out.push([formatChange(snap.change_1y, snap.change_unit), "over 1 year"]);
  return out.filter(([v]) => v);
}

function chipFor(key, insights) {
  const t = insights?.topics?.[CHIP_FROM[key]];
  return t?.chip ? chipEl(t.chip) : null;
}

// --- Hero --------------------------------------------------------------------------------

function renderHero(cc, country) {
  $("hero-eyebrow").textContent = `${country.name} · ${country.central_bank} · ${country.currency}`;
  $("hero-headline").textContent = country.insights?.headline || country.name;
  $("hero-updated").textContent = `Data updated ${formatUpdated(state.snapshot.generated_at)}. `
    + "pp = percentage points; bp = basis points (100 bp = 1 percentage point).";
  const note = $("country-note");
  note.hidden = !country.note;
  note.textContent = country.note || "";
  document.title = `${country.name} · Global Macro Monitor`;

  const stats = KEY_STATS.map((s) => (country.indicators[s.key] ? s : s.fallback)).filter((s) => s && country.indicators[s.key]);
  const anchor = { gdp: "growth", cpi: "inflation", policy_rate: "rates", fx: "markets", equity: "markets" };
  $("key-stats").replaceChildren(...stats.map((s) => {
    const snap = country.indicators[s.key];
    const label = s.key === "equity" ? snap.label : s.label;
    return el("a", { class: "key-stat", href: `#${anchor[s.key]}` },
      el("div", { class: "label", text: label }),
      el("div", { class: "value", text: formatValue(snap.value, snap.unit) }),
      chipFor(s.key, country.insights));
  }));
}

// --- Topic sections ----------------------------------------------------------------------

function statCard(key, snap, points, insights) {
  const label = key === "equity" || key === "fx" ? snap.label : LABEL[key] || snap.label;
  const meta = el("div", { class: "meta" }, el("span", { text: snap.period }));
  for (const [value, what] of changesFor(key, snap, points)) {
    meta.append(el("span", {}, el("b", { text: value }), document.createTextNode(` ${what}`)));
  }
  const node = el("div", { class: "stat", title: [snap.source, snap.note].filter(Boolean).join(". ") },
    el("div", { class: "label", text: label }),
    chipFor(key, insights) || el("span"),
    el("div", { class: "value", text: formatValue(snap.value, snap.unit) }),
    el("span"),
    meta);
  if (snap.stale) node.append(staleEl(`Not updated since ${snap.period}`));
  return node;
}

function rangeBounds(series) {
  const end = Math.max(...Object.values(series.indicators).map((s) => s.points.at(-1)?.[0] ?? 0));
  const years = RANGES.find(([l]) => l === state.range)[1];
  if (years == null) return [-Infinity, Infinity];
  const d = new Date(end);
  return [Date.UTC(d.getUTCFullYear() - years, d.getUTCMonth(), d.getUTCDate()), Infinity];
}

function csvFor(seriesList) {
  const dates = [...new Set(seriesList.flatMap((s) => s.points.map((p) => p[0])))].sort((a, b) => a - b);
  const maps = seriesList.map((s) => new Map(s.points));
  const iso = (t) => new Date(t).toISOString().slice(0, 10);
  const header = ["date", ...seriesList.map((s) => `"${s.name.replace(/"/g, '""')}"`)].join(",");
  return [header, ...dates.map((t) => [iso(t), ...maps.map((m) => m.get(t) ?? "")].join(","))].join("\n");
}

function dataTable(def, seriesList, range) {
  const anchor = seriesList[0];
  const recent = anchor.points.filter((p) => p[0] >= range[0]).slice(-12).reverse();
  const head = el("tr", {}, el("th", { text: "Period" }), ...seriesList.map((s) => el("th", { text: s.name })));
  const body = recent.map(([t, v]) => el("tr", {},
    el("td", { text: periodLabel(t, anchor.frequency) }),
    ...seriesList.map((s) => {
      const p = s === anchor ? [t, v] : valueAtOrBefore(s.points, t);
      return el("td", { text: p ? formatValue(p[1], s.unit) : "–" });
    })));
  const download = el("button", { class: "download", type: "button", text: "Download full history (CSV)",
    onclick: () => {
      const a = el("a", { href: URL.createObjectURL(new Blob([csvFor(seriesList)], { type: "text/csv" })),
        download: `${state.country}-${def.id}.csv` });
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } });
  return [el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, head), el("tbody", {}, ...body))), download];
}

function chartCard(cc, country, series, def) {
  const meta = country.indicators;
  const seriesList = def.keys.filter((k) => series.indicators[k]).map((k, i) => ({
    key: k, name: SERIES_NAME[k] || series.indicators[k].label, color: COLORS[i], step: k === "policy_rate",
    ...series.indicators[k],
  }));
  if (!seriesList.length) return null;

  const title = typeof def.title === "function" ? def.title(meta) : def.title;
  const sub = typeof def.sub === "function" ? def.sub(meta, cc) : def.sub;
  const freqs = [...new Set(seriesList.map((s) => FREQ_WORD[s.frequency]))].join(" and ");
  const srcs = [...new Set(seriesList.map((s) => s.source.split(",")[0]))].join(" and ");
  const notes = def.id === "curve" ? [] : seriesList.map((s) => s.note).filter(Boolean);
  const subline = [sub, `${freqs[0].toUpperCase()}${freqs.slice(1)} data from ${srcs}`, ...notes].filter(Boolean).join(". ") + ".";

  const target = def.target && country.inflation_target != null
    ? { value: country.inflation_target, label: `${country.inflation_target}% target` } : null;
  const showRecessions = cc === "US" && series.recessions.length > 0;

  const legendItems = [];
  if (seriesList.length > 1) {
    for (const s of seriesList) legendItems.push(el("li", {}, el("i", { style: `background:${s.color}` }), document.createTextNode(s.name)));
  }
  const bandItem = showRecessions ? el("li", {}, el("i", { class: "band" }), document.createTextNode("US recession")) : null;
  if (bandItem) legendItems.push(bandItem);
  const legend = legendItems.length ? el("ul", { class: "legend", "data-series": String(seriesList.length) }, ...legendItems) : null;

  const box = el("div", { class: "chart" });
  const details = el("details", { class: "data" }, el("summary", { text: "View data" }));
  details.addEventListener("toggle", () => {
    if (!details.open) { details.replaceChildren(details.firstChild); return; }
    details.append(...dataTable(def, seriesList, rangeBounds(series)));
  });

  const latest = seriesList.map((s) => `${s.name} ${formatValue(s.points.at(-1)[1], s.unit)}`).join(", ");
  state.charts.push({ box, details, bandItem, opts: {
    kind: def.kind || "line", series: seriesList, frequency: seriesList[0].frequency, unit: seriesList[0].unit,
    zeroLine: !!def.zero, reference: target, recessions: showRecessions ? series.recessions : [],
    label: `${title}. Latest: ${latest}. Use the arrow keys to read values.`,
  }});

  return el("article", { class: "card", "aria-labelledby": `chart-${def.id}` },
    el("h3", { id: `chart-${def.id}`, text: title }),
    el("p", { class: "sub", text: subline }),
    legend, box, details);
}

function renderTopics(cc, country, series) {
  const root = $("topics");
  root.replaceChildren();
  state.charts = [];
  let n = 0;
  for (const topic of TOPICS) {
    const cards = topic.charts.map((def) => chartCard(cc, country, series, def)).filter(Boolean);
    if (!cards.length) continue;
    n += 1;

    const story = el("div", { class: "story" });
    for (const k of topic.insights) {
      const t = country.insights?.topics?.[k];
      if (t) story.append(el("p", { class: "insight", text: t.text }));
    }
    const stats = topic.stats.filter((k) => country.indicators[k]);
    story.append(el("div", { class: "stats" },
      ...stats.map((k) => statCard(k, country.indicators[k], series.indicators[k]?.points, country.insights))));
    const terms = topic.explain.filter((e) => !e.key || country.indicators[e.key]);
    story.append(el("details", { class: "explain" },
      el("summary", { text: "What does this mean?" }),
      el("dl", {}, ...terms.flatMap((e) => [el("dt", { text: e.term }), el("dd", { text: e.text })]))));

    root.append(el("section", { class: "topic", id: topic.id, "aria-labelledby": `${topic.id}-h` },
      el("div", { class: "topic-head" },
        el("span", { class: "topic-num", text: String(n).padStart(2, "0") }),
        el("h2", { id: `${topic.id}-h`, text: topic.question })),
      el("div", { class: "topic-body" }, story, el("div", { class: "charts" }, ...cards))));
  }
}

function drawCharts() {
  hideTooltip();
  const series = state.series[state.country];
  if (!series) return;
  const range = rangeBounds(series);
  const inRange = series.recessions.some(([a, b]) => (b ?? Infinity) >= range[0] && a <= range[1]);
  for (const c of state.charts) {
    timeChart(c.box, { ...c.opts, range });
    if (c.bandItem) {
      c.bandItem.hidden = !inRange;
      const legend = c.bandItem.parentElement;
      legend.hidden = !inRange && legend.dataset.series === "1";
    }
    if (c.details.open) c.details.open = false;
  }
}

// --- Page --------------------------------------------------------------------------------

function renderSources(snapshot) {
  const seen = new Map();
  for (const c of Object.values(snapshot.countries)) {
    for (const s of Object.values(c.indicators)) if (!seen.has(s.source)) seen.set(s.source, s.source_url);
  }
  $("sources").replaceChildren(...[...seen].sort().map(([name, url]) =>
    el("li", {}, el("a", { href: url, rel: "noopener", text: name }))));
}

let updateToken = 0;
async function update() {
  const token = ++updateToken;
  renderControls();
  writeURL();
  const cc = state.country;
  const country = state.snapshot.countries[cc];
  renderHero(cc, country);
  $("topics").style.opacity = "0.5";
  try {
    const series = await loadSeries(cc);
    if (token !== updateToken) return;   // a newer selection won
    renderTopics(cc, country, series);
    drawCharts();
  } catch (e) {
    showError(e);
  } finally {
    $("topics").style.opacity = "";
  }
}

function showError(e) {
  const box = $("load-error");
  box.hidden = false;
  box.textContent = `Couldn't load the data (${e.message}). Please try again shortly.`;
}

function setupResize() {
  let frame = 0, lastWidth = 0;
  new ResizeObserver((entries) => {
    const w = Math.round(entries[0].contentRect.width);
    if (w === lastWidth) return;
    lastWidth = w;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(drawCharts);
  }).observe($("main"));
  window.addEventListener("scroll", hideTooltip, { passive: true });
}

async function main() {
  readURL();
  setupTheme();
  try {
    state.snapshot = await getJSON("snapshot.json");
  } catch (e) {
    showError(e);
    return;
  }
  renderSources(state.snapshot);
  await update();
  setupResize();
}

main();
