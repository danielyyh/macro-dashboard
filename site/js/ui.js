// Shared UI helpers for both pages. Text is always set with textContent, never innerHTML.

export const $ = (id) => document.getElementById(id);

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  node.append(...children.filter(Boolean));
  return node;
}

export async function getJSON(path) {
  const r = await fetch(`data/${path}`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

const NS = "http://www.w3.org/2000/svg";

// One icon shape per tone, so status never depends on colour alone.
const ICONS = {
  neutral: "M8 4a4 4 0 1 1 0 8 4 4 0 0 1 0-8z",
  good: "M8 1a7 7 0 1 1 0 14A7 7 0 0 1 8 1zm3.2 4.6L7 9.8 4.8 7.6 3.7 8.7 7 12l5.3-5.3z",
  warning: "M8 1.5 15 14H1zM7.2 6v4h1.6V6zm0 5v1.6h1.6V11z",
  serious: "M8 .8 15.2 8 8 15.2.8 8zM7.2 4.5v4.5h1.6V4.5zm0 5.5v1.6h1.6V10z",
};

function icon(tone) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", ICONS[tone] || ICONS.neutral);
  path.setAttribute("fill-rule", "evenodd");
  svg.append(path);
  return svg;
}

export function chipEl({ label, tone = "neutral" }) {
  const node = el("span", { class: "chip", "data-tone": tone });
  node.append(icon(tone), document.createTextNode(label));
  return node;
}

export function staleEl(text) {
  const node = el("span", { class: "stale" });
  node.append(icon("warning"), document.createTextNode(text));
  return node;
}

export function segmented(container, options, selected, onPick) {
  container.replaceChildren(...options.map(([value, label]) => el("button", {
    type: "button", role: "radio", "aria-checked": String(value === selected), "data-value": value, text: label,
    tabindex: value === selected ? "0" : "-1", onclick: () => onPick(value),
  })));
  container.onkeydown = (e) => {
    const dir = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!dir) return;
    const i = options.findIndex(([v]) => v === selected);
    const next = options[(i + dir + options.length) % options.length][0];
    onPick(next);
    container.querySelector(`[data-value="${next}"]`)?.focus();
    e.preventDefault();
  };
  container.querySelector('[aria-checked="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

export function setupTheme() {
  $("theme-toggle")?.addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch (err) { /* private mode */ }
  });
}
