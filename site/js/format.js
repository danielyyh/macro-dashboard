// Number, date and unit formatting shared by tiles, charts and tables.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function parseDate(s) {
  // "YYYY-MM-DD" as a UTC date, so nothing shifts with the viewer's time zone.
  const [y, m, d] = s.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

export function periodLabel(t, frequency) {
  const d = new Date(t);
  const y = d.getUTCFullYear();
  if (frequency === "Q") return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${y}`;
  if (frequency === "M") return `${MONTHS[d.getUTCMonth()]} ${y}`;
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${y}`;
}

export function shortMonth(t) {
  const d = new Date(t);
  return `${MONTHS[d.getUTCMonth()]} '${String(d.getUTCFullYear()).slice(2)}`;
}

function grouped(x, digits) {
  return x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** How many decimals a value of this unit deserves. */
function digitsFor(value, unit) {
  if (unit === "%") return 2;
  if (unit === "fx") return Math.abs(value) < 10 ? 4 : 2;
  return Math.abs(value) >= 1000 ? 0 : 2;
}

export function formatValue(value, unit) {
  if (value == null || Number.isNaN(value)) return "–";
  const s = grouped(value, digitsFor(value, unit));
  return unit === "%" ? `${s}%` : s;
}

/** Axis ticks: fewer decimals, compact thousands. */
export function formatTick(value, unit, step) {
  const abs = Math.abs(value);
  if (unit !== "%" && abs >= 10000) return `${grouped(value / 1000, step >= 1000 ? 0 : 1)}K`;
  const digits = step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  return grouped(value, digits) + (unit === "%" ? "%" : "");
}

const SIGN = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");

/** A change in its own unit: "+0.25 pp", "−25 bp", "+1.4%", "+2.1 pts". */
export function formatChange(change, changeUnit) {
  if (change == null || Number.isNaN(change)) return null;
  const abs = Math.abs(change);
  switch (changeUnit) {
    case "bp": return `${SIGN(Math.round(change))}${grouped(Math.round(abs), 0)} bp`;
    case "pp": return `${SIGN(change)}${grouped(abs, 2)} pp`;
    case "pct": return `${SIGN(change)}${grouped(abs, 2)}%`;
    case "pts": return `${SIGN(change)}${grouped(abs, 2)} pts`;
    default: return `${SIGN(change)}${abs}`;
  }
}

export function formatUpdated(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZoneName: "short",
  });
}
