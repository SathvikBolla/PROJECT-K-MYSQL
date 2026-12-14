import {api, watchRevision} from "./dataset.js";
import {attachBasemap} from "./leaflet-basemap.js";
import {NativeMap} from "./native-map.js";
import {Navigation, metres, duration} from "./navigation.js";
import {CLASSES, donut, html, swatch} from "./severity.js";

const byId = id => document.getElementById(id);
const state = byId("state"), city = byId("city"), citySearch = byId("city-search");
const departure = byId("departure"), find = byId("find"), form = byId("journey");
const status = byId("request-status"), hint = byId("journey-hint"), notice = byId("dataset-notice");
const results = byId("results"), cards = byId("route-cards"), popup = byId("popup");
const severityFilters = new Set(CLASSES.map(([id]) => id));
const endpoint = key => ({
  key, select: byId(key), query: byId(`${key}-query`), search: byId(`${key}-search`),
  feedback: byId(`${key}-status`), button: byId(`${key}-map`), matches: [],
});
const pickup = endpoint("pickup"), destination = endpoint("destination"), endpoints = [pickup, destination];
let cities = [], places = [], nextLocationOffset, cityCenter, offlineMapId, pickTarget;
let comparison, selected, markers = [], nextCursor = null;
let routing, cityRequest, cityLookup, placeRequest, markerRequest, mapRequest, locationPageRequest, viewportTimer;
let observedRevision, refreshGeneration = 0;

const mapStatus = byId("map-status"), mapShell = byId("map-shell");
const streetTiles = () => mapShell.classList.contains("tiles-drawn");
const map = new NativeMap(byId("basemap"), byId("map"), {
  onRoute: id => chooseRoute(id), onMarker: showMarker, onViewport: scheduleMap, onMapPick: pickOnMap,
  minScale: 1600,
});
attachBasemap(map, byId("tile-basemap"), document.querySelector(".attribution"), available => {
  if (!pickTarget) mapStatus.textContent = available ? "Street map" : city.value ? "Journey map" : "Choose a city.";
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
  byId("route-attribution").hidden = true;
  popup.hidden = true;
  byId("fit").disabled = true;
  map.routes = [];
  map.markers = [];
  map.origin = map.destination = null;
  simulation.setRoute(null);
}

function choices(target) {
  return [...places, ...target.matches, ...(target.point ? [target.point] : [])];
}

function choice(target) {
  return choices(target).find(row => String(row.id) === target.select.value);
}

function updateButton() {
  const [a, b] = endpoints.map(choice);
  const same = a && b && Math.hypot(a.latitude - b.latitude, a.longitude - b.longitude) < .000006;
  find.disabled = !city.value || !a || !b || same || Boolean(routing && !routing.signal.aborted);
  if (same) status.textContent = "Choose different locations.";
}

const aliases = {st: "saint", ft: "fort", mt: "mount", nyc: "new york"};
function cityKey(value) {
  const words = value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().match(/[a-z0-9]+/g) ?? [];
  return words.map(word => aliases[word] ?? word).join(" ");
}

function filterCities() {
  const query = cityKey(citySearch.value);
  byId("find-city").hidden = !state.value || query.length < 2 || cities.some(row =>
    [row.name, ...row.aliases].some(name => cityKey(name) === query));
  options(city, cities.filter(row => row.id === city.value ||
    [row.name, row.label, ...row.aliases].some(name => cityKey(name).includes(query))), "Choose a city");
}

function updateOptions() {
  for (const target of endpoints) {
    const unique = new Map(choices(target).map(row => [String(row.id), row]));
    options(target.select, [...unique.values()], `Choose a ${target.key}`);
  }
  updateButton();
}

function preview() {
  clearRoutes();
  status.textContent = "";
  [map.origin, map.destination] = endpoints.map(target => choice(target));
  map.draw();
  updateButton();
}

function armMap(target, scroll = false) {
  pickTarget = target;
  byId("use-center").hidden = !target;
  mapShell.classList.toggle("picking-location", Boolean(target));
  for (const row of endpoints) row.button.setAttribute("aria-pressed", String(row === target));
  mapStatus.textContent = target ? `Select the ${target.key} on the map.` : streetTiles() ? "Street map" : "Journey map";
  if (target && scroll) {
    target.feedback.textContent = `Tap the map to place your ${target.key} pin.`;
    mapShell.scrollIntoView({block: "nearest"});
    map.canvas.focus({preventScroll: true});
  }
}

function pickOnMap([longitude, latitude]) {
  const target = pickTarget;
  if (!target) return false;
  if (!Number.isFinite(latitude) || Math.abs(latitude) > 85 || !Number.isFinite(longitude)) {
    target.feedback.textContent = "Choose a point within the map.";
    return true;
  }
  longitude = ((longitude + 180) % 360 + 360) % 360 - 180;
  target.point = {id: "map", label: `Map pin · ${latitude.toFixed(5)}, ${longitude.toFixed(5)}`,
    latitude, longitude, selection: {kind: "map", latitude, longitude}};
  armMap(null);
  updateOptions();
  target.select.value = "map";
  target.feedback.textContent = "Map pin selected.";
  preview();
  target.select.focus();
  return true;
}

async function searchPlaces(target) {
  const query = target.query.value.trim();
  if (query.length < 2) {
    target.feedback.textContent = "Enter a street, address or place name.";
    return;
  }
  const request = target.request = new AbortController();
  target.search.disabled = true;
  target.feedback.textContent = "Searching places…";
  try {
    const params = new URLSearchParams({geography_id: city.value, q: query});
    const data = await api(`/routing/places?${params}`, {signal: request.signal});
    if (request.signal.aborted) return;
    const existing = choice(target);
    const preserve = existing && target.matches.includes(existing);
    target.matches = preserve ? [...data.items, existing] : [...data.items];
    updateOptions();
    if (data.items.length === 1 && !existing) {
      target.select.value = data.items[0].id;
      preview();
    }
    target.feedback.textContent = !data.items.length ? "No places found. Try another search or choose on the map." :
      data.items.length === 1 && !existing ? "" : "Choose a matching location from the list.";
    target.select.focus();
  } catch (error) {
    if (!request.signal.aborted) target.feedback.textContent = error.message;
  } finally {
    if (target.request === request) target.search.disabled = false;
  }
}

function resetPlaces() {
  ++refreshGeneration;
  clearRoutes();
  armMap(null);
  placeRequest?.abort();
  locationPageRequest?.abort();
  mapRequest?.abort();
  byId("endpoints").disabled = true;
  nextLocationOffset = null;
  byId("more-locations").hidden = true;
  byId("more-locations").disabled = false;
  byId("choice-notice").hidden = true;
  for (const target of endpoints) {
    target.request?.abort();
    target.search.disabled = false;
    target.select.value = target.query.value = target.feedback.textContent = "";
    target.matches = [];
    target.point = null;
  }
  places = [];
  cityCenter = offlineMapId = null;
  map.setRoads([]);
  map.draw();
  status.textContent = notice.textContent = "";
  updateOptions();
}

state.addEventListener("change", async () => {
  cityRequest?.abort();
  cityLookup?.abort();
  byId("find-city").disabled = false;
  resetPlaces();
  cities = [];
  city.value = citySearch.value = "";
  city.disabled = citySearch.disabled = true;
  filterCities();
  hint.textContent = state.value ? "Loading cities…" : "Choose a state and city.";
  if (!state.value) return;
  const request = cityRequest = new AbortController();
  try {
    cities = await api(`/routing/geography/cities?state=${state.value}`, {signal: request.signal});
    if (request.signal.aborted) return;
    filterCities();
    city.disabled = citySearch.disabled = false;
    hint.textContent = "Choose a city.";
  } catch (error) {
    if (!request.signal.aborted) hint.textContent = error.message;
  }
});

function locationOptions(id, signal, offset = 0) {
  const params = new URLSearchParams({geography_id: id, offset});
  return api(`/routing/geography/locations?${params}`, {signal});
}

city.addEventListener("change", async () => {
  resetPlaces();
  if (!city.value) {
    hint.textContent = "Choose a city.";
    return;
  }
  const request = placeRequest = new AbortController();
  hint.textContent = "Loading locations…";
  try {
    const data = await locationOptions(city.value, request.signal);
    if (request.signal.aborted) return;
    applyLocationOptions(data);
    offlineMapId = data.offline_map_city_id;
    cityCenter = [data.longitude, data.latitude];
    byId("endpoints").disabled = false;
    hint.textContent = data.total >= 2 ? "Choose or search for your pickup and destination." :
      "Fewer than two mapped locations are available here. Search or choose a point on the map.";
    updateOptions();
    fitCity();
  } catch (error) {
    if (!request.signal.aborted) hint.textContent = error.message;
  }
});

function applyLocationOptions(data, append = false) {
  places = append ? [...places, ...data.items] : data.items;
  nextLocationOffset = data.next_offset;
  byId("more-locations").hidden = nextLocationOffset == null;
  const feedback = byId("choice-notice");
  feedback.hidden = true;
  updateOptions();
}

byId("more-locations").onclick = async event => {
  if (nextLocationOffset == null) return;
  const button = event.currentTarget;
  const request = locationPageRequest = new AbortController();
  button.disabled = true;
  try {
    const data = await locationOptions(city.value, request.signal, nextLocationOffset);
    if (!request.signal.aborted) applyLocationOptions(data, true);
  } catch (error) {
    if (!request.signal.aborted) {
      const feedback = byId("choice-notice");
      feedback.textContent = error.message;
      feedback.hidden = false;
    }
  } finally {
    if (locationPageRequest === request) button.disabled = false;
  }
};

function fitCity() {
  const saved = places.filter(item => typeof item.id === "number");
  if (saved.length > 1 && offlineMapId && !streetTiles()) {
    map.fit(saved.map(row => [row.longitude, row.latitude]));
  } else if (cityCenter) {
    const [lon, lat] = cityCenter;
    map.fit([[lon - .021, lat - .016], [lon + .021, lat + .016]]);
  } else {
    map.fit([[-125, 24], [-66, 50]]);
  }
}

function scheduleMap(view) {
  clearTimeout(viewportTimer);
  mapRequest?.abort();
  if (!offlineMapId || map.scale < 500000 || streetTiles()) return;
  const target = offlineMapId;
  const request = mapRequest = new AbortController();
  viewportTimer = setTimeout(async () => {
    const params = new URLSearchParams({city_id: target});
    const midX = (view.east + view.west) / 2, midY = (view.north + view.south) / 2;
    const cap = {...view, east: Math.min(view.east, midX + .115), west: Math.max(view.west, midX - .115),
      north: Math.min(view.north, midY + .09), south: Math.max(view.south, midY - .09)};
    for (const [key, value] of Object.entries(cap)) params.set(key, value);
    if (!streetTiles() && !pickTarget) mapStatus.textContent = "Loading roads…";
    try {
      const response = await api(`/map/roads?${params}`, {signal: request.signal});
      if (request.signal.aborted) return;
      map.setRoads(response.items);
      if (!streetTiles() && !pickTarget) mapStatus.textContent = response.truncated ? "Zoom in to show more roads" :
        response.items.length ? "Local street map" : "No street details in view";
    } catch {
      if (!request.signal.aborted) {
        map.setRoads([]);
        if (!streetTiles() && !pickTarget) mapStatus.textContent = "Basemap unavailable for this view";
      }
    }
  }, 140);
}

citySearch.addEventListener("input", () => {
  cityLookup?.abort();
  byId("find-city").disabled = false;
  filterCities();
});
byId("find-city").onclick = async event => {
  const button = event.currentTarget;
  const request = cityLookup = new AbortController();
  const params = new URLSearchParams({state: state.value, q: citySearch.value.trim()});
  button.disabled = true;
  hint.textContent = "Searching for the city…";
  try {
    const matches = await api(`/routing/geography/find-city?${params}`, {signal: request.signal});
    if (request.signal.aborted) return;
    cities = [...new Map([...cities, ...matches].map(row => [row.id, row])).values()];
    filterCities();
    hint.textContent = matches.length ? "Choose a city." : "No matching city found. Check the name and state.";
    if (matches.length === 1) {
      city.value = matches[0].id;
      city.dispatchEvent(new Event("change"));
    }
    if (matches.length) city.focus();
  } catch (error) {
    if (!request.signal.aborted) hint.textContent = error.message;
  } finally {
    if (cityLookup === request) button.disabled = false;
  }
};
citySearch.onkeydown = event => {
  if (event.key === "Enter") {
    event.preventDefault();
    if (!byId("find-city").hidden) byId("find-city").click();
  }
};
for (const target of endpoints) {
  target.select.onchange = () => { target.feedback.textContent = ""; armMap(null); preview(); };
  target.search.onclick = () => searchPlaces(target);
  target.query.onkeydown = event => {
    if (event.key === "Enter") {
      event.preventDefault();
      if (!target.search.disabled) searchPlaces(target);
    }
  };
  target.button.onclick = () => armMap(pickTarget === target ? null : target, true);
}
departure.onchange = preview;
byId("use-center").onclick = () => pickOnMap(map.unproject([map.width / 2, map.height / 2]));
map.canvas.addEventListener("keydown", event => {
  if (event.key === "Escape" && pickTarget) armMap(null);
});
byId("zoom-in").onclick = () => map.zoom(1.45);
byId("zoom-out").onclick = () => map.zoom(1 / 1.45);
byId("reset-map").onclick = fitCity;
byId("fit").onclick = () => { if (selected) map.fit(selected.geometry.coordinates); };

function selection(target) {
  const item = choice(target);
  return item.selection ?? {kind: "place", id: item.id};
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (find.disabled) return;
  armMap(null);
  clearRoutes();
  const request = routing = new AbortController();
  updateButton();
  status.textContent = "Finding routes...";
  try {
    const response = await api("/routing/journey",
      {method: "POST", signal: request.signal, headers: {"Content-Type": "application/json"},
        body: JSON.stringify({geography_id: city.value, origin: selection(pickup),
          destination: selection(destination), departure: departure.value || null})});
    if (request.signal.aborted) return;
    if (!response.routes.length) {
      status.textContent = "No road route could be found between these locations.";
      return;
    }
    if (observedRevision != null && response.dataset_revision != null && observedRevision > response.dataset_revision) {
      status.textContent = "The dataset changed while routes were being compared. Find routes again.";
      return;
    }
    comparison = response;
    status.textContent = `${comparison.routes.length} route${comparison.routes.length === 1 ? "" : "s"} found.`;
    results.hidden = false;
    map.routes = comparison.routes;
    map.origin = comparison.origin;
    map.destination = comparison.destination;
    byId("dataset-revision").textContent = comparison.dataset_revision === null ? "Revision unavailable" :
      `Dataset revision ${comparison.dataset_revision}`;
    byId("route-note").textContent = comparison.departure_sensitive
      ? "Route estimates use the selected or current local departure time."
      : "Route estimates use mapped roads and typical speeds.";
    byId("route-attribution").hidden = comparison.provider !== "osrm";
    const serviceCredit = byId("route-attribution").querySelector("a");
    serviceCredit.textContent = comparison.provider_name ?? "OSRM";
    serviceCredit.href = comparison.provider_name === "OSRM · FOSSGIS"
      ? "https://routing.openstreetmap.de/about.html" : "https://project-osrm.org/";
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

api("/routing/geography/states").then(data => {
  options(state, data.map(row => ({id: row.code, label: row.name})), "Choose a state");
}).catch(error => { hint.textContent = error.message; });
new ResizeObserver((_, observer) => {
  if (map.canvas.clientWidth) {
    map.resize();
    fitCity();
    observer.disconnect();
  }
}).observe(map.canvas);

function stopForUnavailableRevision() {
  if (!comparison) return;
  markerRequest?.abort();
  comparison.routes = comparison.routes.map(route =>
    ({...route, historical: {status: "unavailable", total: null, counts: null, advisories: []}}));
  map.routes = comparison.routes;
  const id = selected?.id;
  selected = undefined;
  renderCards();
  if (id) chooseRoute(id);
  simulation.stop();
  notice.textContent = "Historical evidence could not be verified. Navigation stopped. Find routes again to refresh it.";
}

async function refreshRevision(revision) {
  const firstRead = observedRevision === undefined;
  observedRevision = revision;
  const outdated = comparison && comparison.dataset_revision !== revision;
  if (firstRead && !outdated) return;
  if (!city.value || byId("endpoints").disabled) return;
  const turn = ++refreshGeneration, scope = city.value, from = pickup.select.value, to = destination.select.value;
  const previousCount = places.length;
  locationPageRequest?.abort();
  byId("more-locations").disabled = false;
  if (outdated) {
    clearRoutes();
    updateButton();
    notice.textContent = "The dataset changed. Navigation stopped while route evidence refreshes.";
  }
  try {
    const data = await locationOptions(scope);
    while (data.next_offset !== null && data.items.length < previousCount &&
           turn === refreshGeneration && city.value === scope) {
      const page = await locationOptions(scope, undefined, data.next_offset);
      data.items.push(...page.items);
      data.next_offset = page.next_offset;
    }
    if (turn !== refreshGeneration || city.value !== scope || pickup.select.value !== from || destination.select.value !== to) return;
    applyLocationOptions(data);
    if ((from && !pickup.select.value) || (to && !destination.select.value)) {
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
