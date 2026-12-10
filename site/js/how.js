// "How it works" page: shows the latest pipeline run's status from manifest.json.

import { formatUpdated, parseDate, periodLabel } from "./format.js";
import { $, chipEl, el, getJSON, setupTheme } from "./ui.js";

const COUNTRY = { US: "United States", EA: "Euro area", GB: "United Kingdom", JP: "Japan", SG: "Singapore", CN: "China" };
const EXTRA = { us_curve: "US Treasury yield curve", us_recessions: "US recession dates" };
const STATUS = {
  ok: { label: "Up to date", tone: "good" },
  stale: { label: "Stale", tone: "warning" },
  error: { label: "Failed", tone: "serious" },
};

async function main() {
  setupTheme();
  let manifest, snapshot;
  try {
    [manifest, snapshot] = await Promise.all([getJSON("manifest.json"), getJSON("snapshot.json")]);
  } catch (e) {
    $("status-intro").textContent = `Couldn't load the pipeline status (${e.message}).`;
    return;
  }

  const { summary } = manifest;
  document.querySelectorAll('[data-count="series"]').forEach((n) => { n.textContent = String(summary.total); });
  $("status-intro").textContent = `Last run ${formatUpdated(manifest.generated_at)}. Each row is one data series, `
    + "with the date of its most recent observation.";
  $("status-summary").replaceChildren(
    chipEl({ label: `${summary.ok} up to date`, tone: "good" }),
    chipEl({ label: `${summary.stale} stale`, tone: summary.stale ? "warning" : "neutral" }),
    chipEl({ label: `${summary.error} failed`, tone: summary.error ? "serious" : "neutral" }),
  );

  const head = el("thead", {}, el("tr", {},
    el("th", { text: "Economy" }), el("th", { text: "Series" }), el("th", { text: "Source" }),
    el("th", { text: "Latest data" }), el("th", { text: "Status" })));
  const rows = manifest.series.map((s) => {
    const [cc, key] = s.id.includes(".") ? s.id.split(".") : ["US", s.id];
    const snap = snapshot.countries[cc]?.indicators?.[key];
    const name = snap?.label || EXTRA[s.id] || s.id;
    const latest = snap ? periodLabel(parseDate(snap.date), snap.frequency) : (s.latest || "–");
    const status = STATUS[s.status] || STATUS.error;
    const statusCell = el("td", {}, chipEl(status));
    if (s.messages?.length) statusCell.title = s.messages.join("; ");
    return el("tr", {},
      el("td", { text: COUNTRY[cc] || cc }), el("td", { text: name }),
      el("td", { text: snap?.source?.split(",")[0] || "FRED" }), el("td", { text: latest }), statusCell);
  });
  $("status-table").replaceChildren(head, el("tbody", {}, ...rows));
}

main();
