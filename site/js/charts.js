// Small, dependency-free SVG charts: time-series lines and period bars.
// Specs: 2px lines, <=24px bars with 4px rounded data-ends, hairline grid, recession bands,
// a crosshair tooltip that lists every series, and keyboard access to the same readout.

import { formatTick, formatValue, periodLabel, shortMonth } from "./format.js";

const NS = "http://www.w3.org/2000/svg";
const DAY = 86400000;

function svgEl(tag, attrs = {}, parent) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    // CSS variables only resolve reliably through style, not presentation attributes.
    if ((k === "fill" || k === "stroke") && String(v).startsWith("var(")) el.style[k] = v;
    else el.setAttribute(k, v);
  }
  if (parent) parent.appendChild(el);
  return el;
}

function niceStep(span, count) {
  const raw = span / count;
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}

export function niceTicks(lo, hi, count = 5) {
  if (lo === hi) { const d = Math.abs(lo) * 0.05 || 1; lo -= d; hi += d; }
  const step = niceStep(hi - lo, count);
  const start = Math.floor(lo / step) * step;
  const end = Math.ceil(hi / step) * step;
  const ticks = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Math.round(v / step) * step);
  return { ticks, step };
}

function timeTicks(t0, t1) {
  const days = (t1 - t0) / DAY;
  const out = [];
  const start = new Date(t0);
  if (days <= 1100) {
    const every = days <= 400 ? 3 : 6;
    let y = start.getUTCFullYear(), m = Math.ceil(start.getUTCMonth() / every) * every;
    for (;;) {
      const t = Date.UTC(y, m, 1);
      if (t > t1) break;
      if (t >= t0) out.push({ t, label: shortMonth(t) });
      m += every; if (m >= 12) { y += Math.floor(m / 12); m %= 12; }
    }
    return out;
  }
  const years = days / 365;
  const every = years <= 8 ? 1 : years <= 16 ? 2 : 5;
  let y = Math.ceil(start.getUTCFullYear() / every) * every;
  for (; Date.UTC(y, 0, 1) <= t1; y += every) {
    const t = Date.UTC(y, 0, 1);
    if (t >= t0) out.push({ t, label: String(y) });
  }
  return out;
}

/** Index of the point nearest to t (points sorted by time). */
function nearestIndex(points, t) {
  let lo = 0, hi = points.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid][0] < t) lo = mid + 1; else hi = mid;
  }
  if (lo > 0 && Math.abs(points[lo - 1][0] - t) <= Math.abs(points[lo][0] - t)) return lo - 1;
  return lo;
}

/** Last value at or before t, or null. */
function valueAtOrBefore(points, t) {
  let lo = 0, hi = points.length - 1, found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid][0] <= t) { found = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return found < 0 ? null : points[found];
}

function roundedBar(x, y0, y1, w, r) {
  // y0 = baseline, y1 = data end. Data end rounded, baseline square.
  const h = Math.abs(y1 - y0);
  r = Math.min(r, w / 2, h);
  if (y1 <= y0) { // grows upward
    return `M${x},${y0}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 + r}V${y0}Z`;
  }
  return `M${x},${y0}V${y1 - r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 - r}V${y0}Z`;
}

// --- Tooltip -------------------------------------------------------------------------------

const tooltip = () => document.getElementById("tooltip");

function showTooltip(dateText, rows, anchorRect, x, y) {
  const tip = tooltip();
  const date = document.createElement("div");
  date.className = "tt-date";
  date.textContent = dateText;
  const lines = rows.map(({ color, value, name }) => {
    const row = document.createElement("div");
    row.className = "tt-row";
    const key = document.createElement("i");
    key.style.background = color;
    const b = document.createElement("b");
    b.textContent = value;
    row.append(key, b);
    if (name) { const span = document.createElement("span"); span.textContent = name; row.append(span); }
    return row;
  });
  tip.replaceChildren(date, ...lines);
  tip.hidden = false;
  const tw = tip.offsetWidth, th = tip.offsetHeight;
  let left = anchorRect.left + x + 14;
  if (left + tw > window.innerWidth - 8) left = anchorRect.left + x - tw - 14;
  const top = Math.min(Math.max(8, anchorRect.top + y - th / 2), window.innerHeight - th - 8);
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${top}px`;
}

export function hideTooltip() {
  const tip = tooltip();
  if (tip) tip.hidden = true;
}

// --- Time chart (line or bar) ------------------------------------------------------------

/**
 * @param {HTMLElement} container
 * @param {object} o
 *   kind: "line" | "bar"
 *   series: [{ name, color, points: [[t, v], ...], step?: boolean }]
 *   frequency: "D" | "M" | "Q"  (of the first series; drives tooltip dates)
 *   unit: "%" | "index" | "fx"
 *   range: [t0, t1]
 *   recessions: [[t0, t1|null], ...]
 *   zeroLine: boolean
 *   reference: { value, label }  optional horizontal reference line
 *   label: accessible description
 */
export function timeChart(container, o) {
  container.replaceChildren();
  const W = container.clientWidth, H = container.clientHeight;
  if (!W || !H) return;

  const [r0, r1] = o.range;
  const series = o.series
    .map((s) => ({ ...s, pts: s.points.filter((p) => p[0] >= r0 && p[0] <= r1 && p[1] != null) }))
    .filter((s) => s.pts.length > 0);
  if (!series.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "No data in this range";
    container.append(empty);
    return;
  }
  const isBar = o.kind === "bar";
  const anchor = series[0];

  // Y scale
  let lo = Infinity, hi = -Infinity;
  for (const s of series) for (const [, v] of s.pts) { if (v < lo) lo = v; if (v > hi) hi = v; }
  if (isBar || o.zeroLine) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (o.reference) {
    // Keep the reference line inside the plot, with headroom so it never sits on the edge.
    const pad = Math.max(hi - lo, 1) * 0.08;
    lo = Math.min(lo, o.reference.value - pad);
    hi = Math.max(hi, o.reference.value + pad);
  }
  const { ticks, step } = niceTicks(lo, hi, H < 240 ? 4 : 5);
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const tickLabels = ticks.map((v) => formatTick(v, o.unit, step));
  const left = Math.max(...tickLabels.map((l) => l.length)) * 6.6 + 10;
  const M = { t: 8, r: 10, b: 24, l: left };
  const pw = W - M.l - M.r, ph = H - M.t - M.b;

  // X scale
  let t0 = Math.min(...series.map((s) => s.pts[0][0]));
  let t1 = Math.max(...series.map((s) => s.pts[s.pts.length - 1][0]));
  const periodMs = o.frequency === "Q" ? 91 * DAY : o.frequency === "M" ? 30 * DAY : DAY;
  if (isBar) t1 += periodMs;           // the last bar covers its whole period
  if (t1 === t0) t1 = t0 + periodMs;
  const x = (t) => M.l + ((t - t0) / (t1 - t0)) * pw;
  const xInv = (px) => t0 + ((px - M.l) / pw) * (t1 - t0);
  const y = (v) => M.t + (1 - (v - y0) / (y1 - y0)) * ph;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: "0", "aria-label": o.label || "",
  });
  container.append(svg);

  // Recession bands (behind everything)
  for (const [a, b] of o.recessions || []) {
    const xa = Math.max(x(a), M.l), xb = Math.min(x(b ?? t1), M.l + pw);
    if (xb > xa) svgEl("rect", { class: "recession", x: xa, y: M.t, width: xb - xa, height: ph }, svg);
  }

  // Grid + y ticks
  ticks.forEach((v, i) => {
    const yy = Math.round(y(v)) + 0.5;
    svgEl("line", { class: v === 0 && y0 < 0 ? "baseline" : "gridline", x1: M.l, x2: M.l + pw, y1: yy, y2: yy }, svg);
    const t = svgEl("text", { class: "tick", x: M.l - 8, y: yy + 4, "text-anchor": "end" }, svg);
    t.textContent = tickLabels[i];
  });
  if (y0 >= 0) {
    const yy = Math.round(y(y0)) + 0.5;
    svgEl("line", { class: "baseline", x1: M.l, x2: M.l + pw, y1: yy, y2: yy }, svg);
  }

  // Reference line (e.g. an inflation target), labelled so it never reads as a gridline
  if (o.reference) {
    const yy = Math.round(y(o.reference.value)) + 0.5;
    svgEl("line", { class: "reference", x1: M.l, x2: M.l + pw, y1: yy, y2: yy }, svg);
    const lbl = svgEl("text", { class: "reference-label", x: M.l + 6, y: yy - 6 }, svg);
    lbl.textContent = o.reference.label;
  }

  // X ticks
  let lastX = -Infinity;
  for (const { t, label } of timeTicks(t0, t1)) {
    const xx = x(t);
    if (xx - lastX < 48 || xx > M.l + pw - 12) continue;
    lastX = xx;
    const el = svgEl("text", { class: "tick", x: xx, y: H - 6, "text-anchor": "middle" }, svg);
    el.textContent = label;
  }

  // Marks
  const bars = [];
  if (isBar) {
    const band = pw / ((t1 - t0) / periodMs);
    const w = Math.max(1, Math.min(24, band - 2));
    const base = y(Math.max(0, y0));
    for (const [t, v] of anchor.pts) {
      const cx = x(t + periodMs / 2);
      const p = svgEl("path", { class: "bar", d: roundedBar(cx - w / 2, base, y(v), w, 4), fill: anchor.color }, svg);
      bars.push(p);
    }
  } else {
    for (const s of series) {
      let d = "";
      s.pts.forEach(([t, v], i) => {
        const xx = x(t).toFixed(1), yy = y(v).toFixed(1);
        if (i === 0) d = `M${xx},${yy}`;
        else d += s.step ? `H${xx}V${yy}` : `L${xx},${yy}`;
      });
      svgEl("path", { class: "series-line", d, stroke: s.color }, svg);
    }
    for (const s of series) {
      const [t, v] = s.pts[s.pts.length - 1];
      svgEl("circle", { class: "end-dot", cx: x(t), cy: y(v), r: 4, fill: s.color }, svg);
    }
  }

  // Hover / keyboard layer
  const hover = svgEl("g", { "pointer-events": "none" }, svg);
  const overlay = svgEl("rect", { x: M.l, y: M.t, width: pw, height: ph, fill: "transparent" }, svg);
  let current = anchor.pts.length - 1;

  function show(i) {
    current = Math.max(0, Math.min(anchor.pts.length - 1, i));
    const [t] = anchor.pts[current];
    hover.replaceChildren();
    bars.forEach((b, k) => b.classList.toggle("active", k === current));
    const xx = isBar ? x(t + periodMs / 2) : x(t);
    const rows = [];
    if (!isBar) svgEl("line", { class: "crosshair", x1: xx, x2: xx, y1: M.t, y2: M.t + ph }, hover);
    let yAnchor = M.t + ph / 2;
    series.forEach((s, k) => {
      const p = k === 0 ? anchor.pts[current] : valueAtOrBefore(s.pts, t);
      if (!p) return;
      if (!isBar) svgEl("circle", { class: "end-dot", cx: x(p[0]), cy: y(p[1]), r: 4, fill: s.color }, hover);
      if (k === 0) yAnchor = y(p[1]);
      rows.push({ color: s.color, value: formatValue(p[1], o.unit), name: series.length > 1 ? s.name : "" });
    });
    showTooltip(periodLabel(t, o.frequency), rows, svg.getBoundingClientRect(), xx, yAnchor);
  }

  function clear() {
    hover.replaceChildren();
    bars.forEach((b) => b.classList.remove("active"));
    hideTooltip();
  }

  overlay.addEventListener("pointermove", (e) => {
    const rect = svg.getBoundingClientRect();
    const px = (e.clientX - rect.left) * (W / rect.width);
    const t = xInv(px) - (isBar ? periodMs / 2 : 0);
    show(nearestIndex(anchor.pts, t));
  });
  overlay.addEventListener("pointerleave", clear);
  svg.addEventListener("focus", () => show(current));
  svg.addEventListener("blur", clear);
  svg.addEventListener("keydown", (e) => {
    const moves = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 };
    if (e.key in moves) show(current + moves[e.key]);
    else if (e.key === "Home") show(0);
    else if (e.key === "End") show(anchor.pts.length - 1);
    else if (e.key === "Escape") clear();
    else return;
    e.preventDefault();
  });
}
