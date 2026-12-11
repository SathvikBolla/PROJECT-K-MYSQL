import {api, catalogue, params} from "./dataset.js";
import {attachBasemap} from "./leaflet-basemap.js";
import {GovernmentMap} from "./government-map.js";
import {CLASSES, donut, html, swatch} from "./severity.js";

const $ = id => document.getElementById(id);
const fmt = Number.prototype.toLocaleString;
const count = n => fmt.call(n);
const severity = $("dashboard-severity");
const form = $("spatial-filters");
const state = $("dashboard-state"), city = $("dashboard-city");
let summary, scope, signature, selectedScope, request, mapRequest, timer, extent, view;
let basemapOnce;

export function setupAnalysis() {
  attachBasemap(map, $("gov-tile-basemap"), document.querySelector(".gov-attribution"), available => {
    $("map-source").textContent = available ? "Street tiles · Historical cells use the verified MySQL coordinates" :
      "Street tiles unavailable · Natural Earth context where loaded";
  });
  catalogue(state, city, {statePlaceholder: "Choose a state", cityPlaceholder: "All cities and unassigned",
    unassigned: true, onError: error => { $("scope-status").textContent = error.message; }});
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (state.value) {
      scope = activeFilters();
      selectedScope = [state.value, city.value].join("/");
      loadSummary(true);
    }
  });
  for (const input of [$("dashboard-start"), $("dashboard-end"), severity]) input.addEventListener("change", () => {
    if (selectedScope === [state.value, city.value].join("/")) {
      scope = activeFilters();
      loadSummary(false);
    }
  });
  for (const control of [state, city]) control.addEventListener("change", () => {
    request?.abort();
    mapRequest?.abort();
    scope = summary = extent = null;
    paintSummary();
    map.setCells(null);
    $("scope-status").textContent = "Use Load City to apply the selection.";
  });

  for (const [id, label, color] of CLASSES) {
    severity.append(new Option(id === "Unknown" ? label : `${id} ${label}`, id));
    const field = html("label"), input = html("input");
    input.type = "checkbox";
    input.checked = true;
    input.addEventListener("change", () => {
      if (input.checked) map.layers.add(id); else map.layers.delete(id);
      map.draw();
    });
    field.append(input, swatch(color), document.createTextNode(id === "Unknown" ? label : `${id} ${label}`));
    $("gov-layers").append(field);
  }
  const buttons = [...document.querySelectorAll("[data-mode]")];
  for (const button of buttons) button.addEventListener("click", () => {
    map.mode = button.dataset.mode;
    for (const candidate of buttons) candidate.setAttribute("aria-pressed", String(candidate === button));
    $("density-legend").hidden = map.mode === "severity";
    $("gov-layers").disabled = map.mode === "density";
    map.draw();
  });
  $("gov-layers").disabled = true;
  $("gov-zoom-in").onclick = () => map.zoom(1.7);
  $("gov-zoom-out").onclick = () => map.zoom(1 / 1.7);
  $("gov-fit").onclick = fit;
  $("gov-reset").onclick = fit;
  $("cell-close").onclick = () => { $("cell-popup").hidden = true; };
  return revision => { if (scope && (!summary || revision !== summary.revision)) loadSummary(false); };
}

function activeFilters() {
  return {state: state.value, city_id: city.value === "unassigned" ? "" : city.value,
    unassigned: city.value === "unassigned" ? "true" : "",
    start: $("dashboard-start").value, end: $("dashboard-end").value, severity: severity.value};
}

function fit() {
  if (!extent) return;
  const [south, west, north, east] = extent;
  const pad = Math.max(.005, (north - south) * .07, (east - west) * .07);
  map.fit([[west - pad, south - pad], [east + pad, north + pad]]);
}

const map = new GovernmentMap($("gov-basemap"), $("gov-overlay"), {
  onViewport(next) { view = next; scheduleSpatial(); },
  onCell(cell) {
    $("cell-popup").hidden = false;
    $("cell-detail").textContent = `${count(cell.total)} observations · ${cell.width_m.toFixed(0)} m cell · ` +
      CLASSES.map(([id]) => `${id} ${cell.counts[id]}`).join(" · ") +
      ` · ${cell.latitude.toFixed(4)}, ${cell.longitude.toFixed(4)}`;
  },
});

function paintSummary() {
  for (const [id] of CLASSES) $(`summary-${id.toLowerCase()}`).textContent = summary ? count(summary.counts[id]) : "—";
  $("summary-total").textContent = summary ? count(summary.total) : "—";
  $("gov-distribution").replaceChildren(...(summary ? donut(summary) : [html("p", "Load a city or state to see its recorded severity distribution.")]));
  $("chart-summary").textContent = summary ? `Dataset revision ${summary.revision ?? "—"} · ${count(summary.total)} filtered observations` : "";
}

async function startBasemap() {
  if (!basemapOnce) basemapOnce = fetch("/assets/government-basemap.json").then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(data => {
    map.setContext(data);
    if (!$("gov-map").classList.contains("tiles-drawn")) {
      $("map-source").textContent = "Natural Earth context · generalized highways, boundaries and water";
    }
  }).catch(() => {
    $("map-source").textContent = "Basemap unavailable. Historical cells remain geographically projected.";
  });
  return basemapOnce;
}

async function loadSummary(recenter) {
  request?.abort();
  mapRequest?.abort();
  const run = request = new AbortController();
  $("scope-status").textContent = "Loading filtered totals…";
  $("viewport-status").textContent = "Waiting for the current dataset revision…";
  $("cell-popup").hidden = true;
  $("cell-list").querySelector("ol").replaceChildren();
  summary = null;
  map.setCells(null);
  paintSummary();
  startBasemap();
  try {
    const data = await api(`/government/severity?${params(scope)}`, {signal: run.signal});
    if (run.signal.aborted) return;
    summary = data;
    const title = `${state.selectedOptions[0]?.text} · ${city.selectedOptions[0]?.text}`;
    $("scope-status").textContent = data.total ? `${title} · ${count(data.total)} filtered observations${data.unassigned ? ` · ${data.unassigned} unassigned city` : ""}` :
      `${title} · No active observations match these filters.`;
    $("viewport-status").textContent = data.total ? "Loading cells for this view…" : "No data to project.";
    paintSummary();
    extent = data.bounds;
    const next = [scope.state, scope.city_id, scope.unassigned].join("/");
    if (extent && (recenter || next !== signature || !view)) fit();
    signature = next;
    scheduleSpatial();
  } catch (error) {
    if (!run.signal.aborted) {
      $("scope-status").textContent = error.message;
      $("viewport-status").textContent = "Analytics unavailable.";
    }
  }
}

function scheduleSpatial() {
  clearTimeout(timer);
  mapRequest?.abort();
  if (!summary?.total || !view) return;
  const run = mapRequest = new AbortController();
  timer = setTimeout(async () => {
    const {west, south, east, north} = view;
    const bounds = {west: Math.max(-180, west), south: Math.max(-85.05112878, south),
      east: Math.min(180, east), north: Math.min(85.05112878, north)};
    if (bounds.west >= bounds.east || bounds.south >= bounds.north) {
      map.setCells(null);
      $("viewport-status").textContent = "Viewport is outside the supported map projection.";
      return;
    }
    const zoom = Math.min(19, Math.max(3, Math.round(Math.log2(map.scale / 256))));
    try {
      const data = await api(`/government/spatial?${params({...scope, ...bounds, zoom, revision: summary.revision})}`,
        {signal: run.signal});
      if (run.signal.aborted) return;
      map.setCells(data);
      $("cell-popup").hidden = true;
      $("viewport-status").textContent = data.visible_total ? `${count(data.visible_total)} viewport observations · ${count(data.cells.length)} cells` +
        (data.status === "partial" ? ` · Partial display (${count(data.represented_total)} represented)` : "") :
        "No observations in this viewport.";
      $("cell-list").querySelector("ol").replaceChildren(...data.cells.slice(0, 40).map(cell => {
        const entry = html("li"), button = html("button", `${cell.total} observations · ${cell.latitude.toFixed(4)}, ${cell.longitude.toFixed(4)}`);
        button.type = "button"; button.onclick = () => map.onCell(cell); entry.append(button);
        return entry;
      }));
    } catch (error) {
      if (run.signal.aborted) return;
      if (error.status === 409) loadSummary(false);
      else {
        map.setCells(null);
        $("viewport-status").textContent = error.message;
      }
    }
  }, 165);
}
