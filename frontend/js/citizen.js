import {api, watchRevision} from "./dataset.js";
import {NativeMap} from "./native-map.js";
import {Navigation, metres, duration} from "./navigation.js";
import {CLASSES, donut, html, swatch} from "./severity.js";

const byId = id => document.getElementById(id);
const state = byId("state"), city = byId("city"), pickup = byId("pickup"), destination = byId("destination");
const departure = byId("departure"), citySearch = byId("city-search"), placeSearch = byId("place-search");
const status = byId("request-status"), coverage = byId("coverage"), find = byId("find");
const results = byId("results"), cards = byId("route-cards"), popup = byId("popup");
const severityFilters = new Set(CLASSES.map(([id]) => id));
let cities = [], places = [], comparison, selected, markers = [], nextCursor = null;
let routing, cityRequest, placeRequest, markerRequest, mapRequest, viewportTimer;

let observedRevision, refreshGeneration = 0;
const notice = byId("dataset-notice");

const map = new NativeMap(byId("basemap"), byId("map"), {
  onRoute: id => chooseRoute(id), onMarker: showMarker, onViewport: scheduleMap,
});
const simulation = new Navigation(point => {
  map.vehicle = point;
  map.draw();
}, async route => {
  const snapshot = comparison;
  if (!snapshot || !snapshot.routes.includes(route)) return false;
  try {
    const {revision} = await api("/government/dataset-revision");
    if (comparison !== snapshot) return false;
    if (revision !== snapshot.dataset_revision) {
      refreshRevision(revision);
      return false;
    }
    return true;
  } catch {
    if (comparison === snapshot) stopForUnavailableRevision();
    return false;
  }
});

function options(element, rows, placeholder) {
  const previous = element.value;
  element.replaceChildren(new Option(placeholder, ""), ...rows.map(({id, label}) => new Option(label, id)));
  if (rows.some(row => String(row.id) === previous)) element.value = previous;
}

function clearRoutes() {
  routing?.abort();
  markerRequest?.abort();
  comparison = selected = undefined;
  markers = [];
  results.hidden = true;
  popup.hidden = true;
  byId("fit").disabled = true;
  map.routes = [];
  map.markers = [];
  map.origin = map.destination = null;
  simulation.setRoute(null);
}

function updateButton() {
  find.disabled = !city.value || !pickup.value || !destination.value || !departure.value ||
    pickup.value === destination.value || Boolean(routing && !routing.signal.aborted);
  if (pickup.value && pickup.value === destination.value) status.textContent = "Choose different locations.";
}

function filterCities() {
  const query = citySearch.value.toLocaleLowerCase();
  const old = city.value;
  options(city, cities.filter(r => r.name.toLocaleLowerCase().includes(query) || String(r.id) === old)
    .sort((a, b) => Number(b.routing === "partial") - Number(a.routing === "partial") || a.name.localeCompare(b.name))
    .map(r => ({id: r.id, label: `${r.name} · ${r.routing === "partial" ? "pilot routing" : "historical only"}`})), "Choose a city");
}

function filterPlaces() {
  const query = placeSearch.value.toLocaleLowerCase();
  for (const element of [pickup, destination]) {
    options(element, places.filter(r => r.label.toLocaleLowerCase().includes(query) || String(r.id) === element.value),
      element === pickup ? "Choose a pickup" : "Choose a destination");
  }
  updateButton();
}

function resetPlaces() {
  placeRequest?.abort();
  mapRequest?.abort();
  clearTimeout(viewportTimer);
  places = [];
  pickup.value = destination.value = departure.value = placeSearch.value = "";
  pickup.disabled = destination.disabled = departure.disabled = placeSearch.disabled = true;
  byId("timezone").textContent = "";
  map.setRoads([]);
  byId("map-status").textContent = "Choose a pilot city.";
  status.textContent = "";
  clearRoutes();
  filterPlaces();
}

state.addEventListener("change", async () => {
  cityRequest?.abort();
  resetPlaces();
  cities = [];
  citySearch.value = city.value = "";
  citySearch.disabled = city.disabled = true;
  filterCities();
  if (!state.value) {
    coverage.textContent = "Choose a state to see available cities.";
    return;
  }
  const request = cityRequest = new AbortController();
  const code = state.value;
  coverage.textContent = "Loading the state’s cities…";
  try {
    let cursor = 0;
    const loaded = [];
    do {
      const page = await api(`/catalog/cities?state=${code}&cursor=${cursor}`, {signal: request.signal});
      loaded.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor !== null);
    if (request.signal.aborted) return;
    cities = loaded;
    citySearch.disabled = city.disabled = false;
    filterCities();
    coverage.textContent = `${cities.length} historical cities · ${cities.filter(r => r.routing === "partial").length} pilot areas`;
  } catch (error) {
    if (!request.signal.aborted) coverage.textContent = error.message;
  }
});

city.addEventListener("change", async () => {
  resetPlaces();
  if (!city.value) return;
  const info = cities.find(row => String(row.id) === city.value);
  if (info.routing !== "partial") {
    coverage.textContent = "Historical data is catalogued here. Native Citizen routing is unavailable in this city.";
    return;
  }
  const request = placeRequest = new AbortController();
  coverage.textContent = "Loading verified pilot locations…";
  try {
    const data = await api(`/catalog/locations?city_id=${city.value}`, {signal: request.signal});
    if (request.signal.aborted) return;
    places = data.items;
    coverage.textContent = `Partial pilot coverage · ${places.length} selectable locations. Historical coverage extends beyond the pilot.`;
    if (!places.length) {
      status.textContent = "This pilot has no validated locations in the installed database.";
      return;
    }
    pickup.disabled = destination.disabled = departure.disabled = placeSearch.disabled = false;
    departure.value = data.local_time;
    byId("timezone").textContent = data.timezone;
    filterPlaces();
    fitCity();
  } catch (error) {
    if (!request.signal.aborted) status.textContent = error.message;
  }
});

function fitCity() {
  map.fit(places.map(r => [r.longitude, r.latitude]));
}

function scheduleMap(view) {
  clearTimeout(viewportTimer);
  mapRequest?.abort();
  if (!places.length) return;
  const target = city.value;
  const request = mapRequest = new AbortController();
  viewportTimer = setTimeout(async () => {
    const params = new URLSearchParams({city_id: target});
    const midX = (view.east + view.west) / 2, midY = (view.north + view.south) / 2;
    const cap = {...view, east: Math.min(view.east, midX + .115), west: Math.max(view.west, midX - .115),
      north: Math.min(view.north, midY + .09), south: Math.max(view.south, midY - .09)};
    for (const [key, value] of Object.entries(cap)) params.set(key, value);
    byId("map-status").textContent = "Loading roads…";
    try {
      const response = await api(`/map/roads?${params}`, {signal: request.signal});
      if (request.signal.aborted) return;
      map.setRoads(response.items);
      byId("map-status").textContent = response.truncated ? "Zoom in to show more roads" :
        response.items.length ? "Pilot roads" : "No pilot roads in view";
    } catch {
      if (!request.signal.aborted) {
        map.setRoads([]);
        byId("map-status").textContent = "Basemap unavailable for this view";
      }
    }
  }, 140);
}

citySearch.addEventListener("input", filterCities);
placeSearch.addEventListener("input", filterPlaces);
for (const element of [pickup, destination, departure]) element.addEventListener("change", () => {
  clearRoutes();
  status.textContent = "";
  updateButton();
});
byId("zoom-in").onclick = () => map.zoom(1.45);
byId("zoom-out").onclick = () => map.zoom(1 / 1.45);
byId("reset-map").onclick = fitCity;
byId("fit").onclick = () => { if (selected) map.fit(selected.geometry.coordinates); };

byId("journey").addEventListener("submit", async event => {
  event.preventDefault();
  if (find.disabled) return;
  clearRoutes();
  const request = routing = new AbortController();
  updateButton();
  status.textContent = "Finding routes and matching historical observations…";
  try {
    const response = await api("/routes/compare", {method: "POST", signal: request.signal,
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({city_id: Number(city.value), origin_id: Number(pickup.value),
        destination_id: Number(destination.value), departure: departure.value})});
    if (request.signal.aborted) return;
    if (!response.routes.length) {
      status.textContent = response.status === "timeout" ? "Routing reached its search limit. Try another pair." :
        "No route could be established for this pair and departure within the pilot and restriction policy.";
      return;
    }
    if (observedRevision != null && (response.dataset_revision == null || observedRevision > response.dataset_revision)) {
      status.textContent = "The dataset changed while routes were being compared. Find routes again.";
      return;
    }
    comparison = response;
    status.textContent = `${comparison.routes.length} route${comparison.routes.length === 1 ? "" : "s"} found`;
    results.hidden = false;
    map.routes = comparison.routes;
    map.origin = comparison.origin;
    map.destination = comparison.destination;
    byId("dataset-revision").textContent = comparison.dataset_revision === null ? "Revision unavailable" :
      `Dataset revision ${comparison.dataset_revision}`;
    byId("route-note").textContent = `Passenger car · ${comparison.timezone} · pickup snap ${metres(comparison.origin.snap_distance_m)} · destination snap ${metres(comparison.destination.snap_distance_m)}. ${comparison.limitations.join(" ")}`;
    renderCards();
    chooseRoute(comparison.routes[0].id);
    map.fit(comparison.routes.flatMap(route => route.geometry.coordinates));
  } catch (error) {
    if (!request.signal.aborted) status.textContent = error.message;
  } finally {
    if (routing === request) routing = undefined;
    updateButton();
  }
});

function renderCards() {
  cards.replaceChildren(...comparison.routes.map((route, index) => {
    const button = html("button");
    button.type = "button";
    button.className = "route-card";
    button.dataset.route = route.id;
    button.style.setProperty("--route", route.color);
    const evidence = route.historical;
    const measures = html("span", `${metres(route.distance_m)} · ${duration(route.duration_s)} estimated`);
    measures.className = "route-measures";
    button.append(html("strong", `Route ${index + 1}`), measures,
      html("span", evidence.total === null ? `Evidence ${evidence.status}` :
        `${evidence.total} observations · ${evidence.per_km} per km`));
    if (evidence.counts) button.append(html("span", CLASSES.map(([id]) =>
      `${id} ${evidence.counts[id]} (${evidence.percentages[id]}%)`).join(" · ")));
    button.onclick = () => chooseRoute(route.id);
    return button;
  }));
}

function chooseRoute(id) {
  const route = comparison?.routes.find(row => row.id === id);
  if (!route || route === selected) return;
  markerRequest?.abort();
  selected = route;
  map.selected = id;
  markers = [];
  nextCursor = null;
  popup.hidden = true;
  for (const card of cards.children) card.setAttribute("aria-pressed", String(card.dataset.route === id));
  byId("fit").disabled = false;
  const evidence = route.historical;
  const distribution = byId("distribution");
  if (evidence.total === null) {
    distribution.replaceChildren(html("p", evidence.status === "partial" ?
      "Candidate limit reached. Complete counts and advisories are unavailable." : "Historical evidence is unavailable."));
  } else distribution.replaceChildren(...donut(evidence));
  simulation.setRoute(route);
  renderMarkers();
  if (evidence.total > 0) loadMarkers(0);
}

function renderMarkers() {
  const total = selected?.historical.total;
  const filtered = markers.filter(item => severityFilters.has(item.severity));
  map.markers = filtered;
  map.draw();
  byId("more-markers").hidden = nextCursor === null;
  byId("marker-status").textContent = total == null ? "Markers unavailable for this route." :
    `${filtered.length} visible · ${markers.length} loaded of ${total} matched.`;
  byId("marker-list").replaceChildren(...filtered.map(item => {
    const row = html("li"), button = html("button", `${item.severity} · ${item.street || item.city || item.state} · ${metres(item.along_m)} along route`);
    button.type = "button";
    button.onclick = () => showMarker(item);
    row.append(button);
    return row;
  }));
}

async function loadMarkers(cursor) {
  const route = selected;
  const request = markerRequest = new AbortController();
  byId("more-markers").disabled = true;
  byId("marker-status").textContent = "Loading route observations…";
  try {
    const response = await api(`/routes/${route.id}/observations?revision=${comparison.dataset_revision}&cursor=${cursor}`, {signal: request.signal});
    if (request.signal.aborted || route !== selected) return;
    markers.push(...response.items);
    nextCursor = response.next_cursor;
    renderMarkers();
  } catch (error) {
    if (!request.signal.aborted) {
      if (error.status === 409) {
        const {revision} = await api("/government/dataset-revision").catch(() => ({revision: null}));
        if (revision === null || revision === comparison?.dataset_revision) stopForUnavailableRevision();
        else refreshRevision(revision);
      } else byId("marker-status").textContent = error.message;
    }
  } finally {
    if (markerRequest === request) byId("more-markers").disabled = false;
  }
}

function showMarker(item) {
  byId("popup-title").textContent = `Recorded severity: ${item.severity}`;
  byId("popup-detail").textContent = [
    item.occurred_at ? item.occurred_at.replace("T", " ") : "Date unavailable",
    item.source_timezone, [item.street, item.city, item.state].filter(Boolean).join(", "),
    `Source: ${item.source_name || "unavailable"}`, `${item.distance_m.toFixed(1)} m from route`,
  ].filter(Boolean).join(" · ");
  byId("popup-description").textContent = item.description || "Description unavailable.";
  popup.hidden = false;
}

byId("close-popup").onclick = () => { popup.hidden = true; };
byId("more-markers").onclick = () => { if (nextCursor !== null) loadMarkers(nextCursor); };
for (const [id, label, color] of CLASSES) {
  const field = html("label");
  const control = html("input");
  control.type = "checkbox";
  control.checked = true;
  control.addEventListener("change", () => {
    if (control.checked) severityFilters.add(id); else severityFilters.delete(id);
    popup.hidden = true;
    if (selected) renderMarkers();
  });
  field.append(control, swatch(color), document.createTextNode(id === "Unknown" ? label : `${id} ${label}`));
  byId("filters").append(field);
  const legend = html("span", id === "Unknown" ? label : `${id} ${label}`);
  legend.prepend(swatch(color));
  byId("map-legend").append(legend);
}

api("/catalog/states").then(data => {
  options(state, data.items.map(row => ({id: row.code, label: row.name})), "Choose a state");
}).catch(error => { coverage.textContent = error.message; });

function stopForUnavailableRevision() {
  if (!comparison) return;
  clearRoutes();
  updateButton();
  notice.textContent = "The dataset revision could not be verified. Navigation stopped. Find routes again when the service is available.";
}

async function refreshRevision(revision) {
  const firstRead = observedRevision === undefined;
  observedRevision = revision;
  const outdated = comparison && comparison.dataset_revision !== revision;
  if (firstRead && !outdated) return;
  if (!city.value || !places.length) return;
  const turn = ++refreshGeneration, scope = city.value, from = pickup.value, to = destination.value;
  if (outdated) {
    clearRoutes();
    updateButton();
    notice.textContent = "The dataset changed. Navigation stopped while route evidence refreshes.";
  }
  try {
    const data = await api(`/catalog/locations?city_id=${scope}`);
    if (turn !== refreshGeneration || city.value !== scope || pickup.value !== from || destination.value !== to) return;
    places = data.items;
    coverage.textContent = `Partial pilot coverage · ${places.length} selectable locations. Historical coverage extends beyond the pilot.`;
    filterPlaces();
    if ((from && !pickup.value) || (to && !destination.value)) {
      clearRoutes();
      updateButton();
      notice.textContent = "A selected location is no longer available. Choose a new pickup or destination.";
    } else if (outdated && !find.disabled) {
      byId("journey").requestSubmit();
    }
  } catch (error) {
    if (turn === refreshGeneration) notice.textContent = error.message;
  }
}

watchRevision(refreshRevision, stopForUnavailableRevision);
