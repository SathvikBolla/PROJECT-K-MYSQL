const onNgrokFree = /\.ngrok-free\.(app|dev)$/i.test(window.location.hostname);
let editorCsrf = null;

export function setEditorCsrf(value) {
  editorCsrf = value || null;
}

export async function api(path, options = {}) {
  let response;
  try {
    const request = {credentials: "same-origin", ...options};
    if (editorCsrf && !["GET", "HEAD", "OPTIONS"].includes((request.method || "GET").toUpperCase())) {
      request.headers = new Headers(request.headers);
      request.headers.set("X-CSRF-Token", editorCsrf);
    }
    if (onNgrokFree) {
      request.headers = new Headers(request.headers);
      request.headers.set("ngrok-skip-browser-warning", "1");
    }
    response = await fetch(`/api/v1${path}`, request);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("The service is unreachable. Try again shortly.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) {
    const error = new Error(body?.message || "The service could not complete this request.");
    error.status = response.status;
    throw error;
  }
  return body;
}

const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("project-k-dataset") : null;

export function announceRevision() {
  channel?.postMessage("changed");
}

export function watchRevision(onChange, onFailure = () => {}) {
  let last, pending = false;
  async function check() {
    if (pending) return;
    pending = true;
    try {
      const {revision} = await api("/government/dataset-revision");
      if (revision !== last) {
        last = revision;
        await onChange(revision);
      }
    } catch (error) {
      onFailure(error);
    } finally {
      pending = false;
    }
  }
  const timer = setInterval(() => { if (!document.hidden) check(); }, onNgrokFree ? 60000 : 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  channel?.addEventListener("message", () => check());
  window.addEventListener("pageshow", event => { if (event.persisted) check(); });
  window.addEventListener("pagehide", event => { if (!event.persisted) clearInterval(timer); });
  check();
  return check;
}

let states;
const cities = new Map();

function stateList() {
  if (!states) states = api("/catalog/states").then(data => data.items).catch(error => {
    states = null;
    throw error;
  });
  return states;
}

function cityList(state) {
  if (!cities.has(state)) cities.set(state, (async () => {
    const result = [];
    let cursor = 0;
    do {
      const data = await api(`/catalog/cities?state=${state}&cursor=${cursor}`);
      result.push(...data.items);
      cursor = data.next_cursor;
    } while (cursor !== null);
    return result.sort((a, b) => a.name.localeCompare(b.name));
  })().catch(error => {
    cities.delete(state);
    throw error;
  }));
  return cities.get(state);
}

export function catalogue(state, city, {statePlaceholder, cityPlaceholder, unassigned = false, onError}) {
  let generation = 0;
  const ready = stateList().then(rows => {
    state.replaceChildren(new Option(statePlaceholder, ""), ...rows.map(row => new Option(row.name, row.code)));
  });
  async function load(selected = "") {
    const turn = ++generation;
    city.replaceChildren(new Option(cityPlaceholder, ""));
    city.disabled = true;
    if (!state.value) return;
    try {
      const rows = await cityList(state.value);
      if (turn !== generation) return;
      if (unassigned) city.append(new Option("Unassigned city", "unassigned"));
      city.append(...rows.map(row => new Option(row.name, row.id)));
      city.value = selected;
      city.disabled = false;
    } catch (error) {
      if (turn === generation) onError(error);
    }
  }
  ready.catch(onError);
  state.addEventListener("change", () => load());
  return {ready, load};
}

export function params(values) {
  return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== "" && value != null));
}
