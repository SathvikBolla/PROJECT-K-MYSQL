import {api, announceRevision, catalogue, params} from "./dataset.js";
import {CLASSES, html} from "./severity.js";
import {setupPrediction} from "./government-prediction.js";

const $ = id => document.getElementById(id);
const status = $("manage-status"), dialog = $("record-dialog"), editor = $("record-form");
const managementState = $("manage-state"), managementCity = $("manage-city");
const recordState = $("record-state"), recordCity = $("record-city");
const input = name => editor.elements.namedItem(name);
const PAGE_SIZE = 25;
let entity = "accidents", writable = false, offset = 0, next = null, rowsRequest, dialogRequest, editorCatalogue;
let openItem, operation, requestKey, changed, suggestion;

export function setupManagement(onChanged, recheckRevision) {
  changed = onChanged;
  suggestion = setupPrediction(editor, recordCity);
  catalogue(managementState, managementCity, {statePlaceholder: "All states", cityPlaceholder: "All cities",
    onError: error => { status.textContent = error.message; }});
  editorCatalogue = catalogue(recordState, recordCity, {statePlaceholder: "Choose a state", cityPlaceholder: "Choose a city",
    onError: error => { $("dialog-status").textContent = error.message; }});
  for (const [id, label] of CLASSES) $("manage-severity").append(new Option(id === "Unknown" ? label : `${id} ${label}`, id));
  for (const button of document.querySelectorAll("[data-entity]")) button.onclick = () => {
    entity = button.dataset.entity;
    for (const peer of document.querySelectorAll("[data-entity]")) peer.setAttribute("aria-pressed", String(peer === button));
    document.querySelectorAll(".accident-filter").forEach(field => { field.hidden = entity === "locations"; });
    offset = 0;
    $("manage-search").value = "";
    setWriteButton();
    loadRows();
  };
  $("manage-filters").onsubmit = event => { event.preventDefault(); offset = 0; loadRows(); };
  $("refresh-records").onclick = () => {
    recheckRevision();
    loadRows();
  };
  $("previous-page").onclick = () => { offset = Math.max(0, offset - PAGE_SIZE); loadRows(); };
  $("next-page").onclick = () => { if (next !== null) { offset = next; loadRows(); } };
  $("add-record").onclick = () => openDialog("add");
  $("dialog-close").onclick = () => { dialogRequest?.abort(); dialog.close(); };
  dialog.addEventListener("close", () => suggestion(null, false));
  dialog.addEventListener("cancel", () => dialogRequest?.abort());
  $("confirm-delete").onclick = () => save("DELETE", {expected_version: openItem.version});
  editor.onsubmit = event => {
    event.preventDefault();
    const model = formModel();
    if (operation === "add") save("POST", {...model, request_key: requestKey});
    else {
      const old = formOriginal(openItem);
      const edited = Object.fromEntries(Object.entries(model).filter(([k, v]) => old[k] !== v));
      if (!Object.keys(edited).length) {
        $("dialog-status").textContent = "Change a field before saving.";
        return;
      }
      save("PATCH", {...edited, expected_version: openItem.version});
    }
  };
  async function refreshCapability() {
    try {
      const data = await api("/government/write-capability");
      writable = data.enabled;
      $("write-status").textContent = writable ?
        data.mode === "editor-session" ? "Editor access enabled · authenticated session" :
          `Writes enabled · ${data.mode} · anonymous actor` :
        "Viewing is public. Sign in as an editor to change records or request predictions.";
    } catch (error) {
      writable = false;
      $("write-status").textContent = "Editing unavailable. " + error.message;
    }
    if (!writable && dialog.open) { dialogRequest?.abort(); dialog.close(); }
    setWriteButton();
    await loadRows();
  }
  refreshCapability();
  return {refresh: () => loadRows(), refreshCapability};
}

function setWriteButton() {
  $("add-record").hidden = !writable;
  $("add-record").textContent = entity === "accidents" ? "Add Accident" : "Add Location";
}

function rowFilters() {
  const accident = entity === "accidents";
  return {state: managementState.value, city_id: managementCity.value, q: $("manage-search").value.trim(),
    severity: accident ? $("manage-severity").value : "", origin: accident ? $("manage-origin").value : "",
    start: accident ? $("manage-start").value : "", end: accident ? $("manage-end").value : "",
    offset, sort: $("manage-sort").value, limit: PAGE_SIZE};
}

async function loadRows() {
  rowsRequest?.abort();
  const run = rowsRequest = new AbortController();
  const type = entity;
  status.textContent = "Loading records…";
  $("previous-page").disabled = $("next-page").disabled = true;
  try {
    const data = await api(`/government/${type}?${params(rowFilters())}`, {signal: run.signal});
    if (run.signal.aborted) return;
    next = data.next_offset;
    if (!data.items.length && offset) {
      offset = Math.max(0, offset - PAGE_SIZE);
      return loadRows();
    }
    const accident = type === "accidents";
    const names = accident ? ["ID", "State / city", "Severity", "Date", "Source", "Actions"] :
      ["ID", "Location", "State / city", "Routing", "Source", "Actions"];
    const head = html("tr");
    for (const name of names) { const cell = html("th", name); cell.scope = "col"; head.append(cell); }
    $("record-head").replaceChildren(head);
    $("record-rows").replaceChildren(...data.items.map(item => tableRow(item, accident)));
    $("page-number").textContent = `Page ${1 + Math.floor(offset / PAGE_SIZE)}`;
    $("previous-page").disabled = offset === 0;
    $("next-page").disabled = next === null;
    const message = data.items.length ? `${data.items.length} records on this page · revision ${data.revision ?? "—"}` :
      "No active records match these filters.";
    status.textContent = message;
  } catch (error) {
    if (!run.signal.aborted) {
      $("record-rows").replaceChildren();
      status.textContent = error.message;
    }
  }
}

function tableRow(item, accident) {
  const row = html("tr");
  row.dataset.recordId = item.id;
  const where = `${item.state} · ${item.city || "Unassigned"}`;
  const provenance = accident && item.origin === "historical" ?
    (item.change_actor ? "Modified historical" : "Imported historical") : item.source_name;
  const data = accident ? [item.id, where, item.severity, item.occurred_at?.slice(0, 10) || "Unavailable", provenance] :
    [item.id, item.name, where, routingName(item.routing), provenance];
  for (const value of data) row.append(html("td", value));
  const actions = html("td");
  for (const [mode, label] of [["view", "View"], ["edit", "Edit"], ["remove", accident ? "Delete" : "Deactivate"]]) {
    if (mode !== "view" && !writable) continue;
    const button = html("button", label);
    button.type = "button";
    button.setAttribute("aria-label", `${label} record ${item.id}`);
    button.onclick = () => openDialog(mode, item.id);
    actions.append(button);
  }
  row.append(actions);
  return row;
}

function routingName(info) {
  return {validated: "Validated pilot location", pending: "Pending routing review", unsupported: "No supported road network",
    deactivated: "Deactivated"}[info];
}

function formOriginal(item) {
  return {state: item.state, city_id: item.city_id, latitude: item.latitude, longitude: item.longitude,
    ...(entity === "locations" ? {name: item.name} : {severity: item.severity, description: item.description,
      occurred_at: item.occurred_at?.slice(0, 16) || null, street: item.street || null})};
}

function formModel() {
  const data = {state: recordState.value, city_id: recordCity.value ? Number(recordCity.value) : null,
    latitude: Number(input("latitude").value), longitude: Number(input("longitude").value)};
  if (entity === "locations") return {...data, name: input("name").value.trim()};
  return {...data, severity: input("severity").value, description: input("description").value.trim() || null,
    occurred_at: input("occurred_at").value || null, street: input("street").value.trim() || null,
    ...(operation === "add" ? {source_reference: input("source_reference").value.trim() || null} : {})};
}

async function openDialog(mode, id) {
  dialogRequest?.abort();
  const run = dialogRequest = new AbortController();
  operation = mode;
  openItem = null;
  requestKey = mode === "add" ? crypto.randomUUID() : null;
  const isAccident = entity === "accidents";
  const label = isAccident ? "Accident" : "Location";
  $("record-title").textContent = mode === "add" ? `Add ${label}` :
    `${{view: label, edit: `Edit ${label}`, remove: isAccident ? "Delete Accident" : "Deactivate Location"}[mode]} #${id}`;
  $("dialog-status").textContent = id ? "Loading record…" : "";
  $("record-detail").replaceChildren();
  $("confirm-delete").hidden = editor.hidden = true;
  suggestion(null, false);
  if (!dialog.open) dialog.showModal();
  try {
    if (id) openItem = await api(`/government/${entity}/${id}`, {signal: run.signal});
    if (run.signal.aborted) return;
    $("dialog-status").textContent = "";
    if (mode === "view") {
      showDetail(openItem, isAccident);
      suggestion(openItem, isAccident && openItem.origin === "historical");
      return;
    }
    if (mode === "remove") {
      $("record-detail").append(html("p", isAccident ?
        `Remove accident #${id} in ${openItem.city || openItem.state} from active analysis?` :
        `Deactivate ${openItem.name} (#${id}) and withdraw it from Citizen routing?`));
      $("confirm-delete").hidden = false;
      return;
    }
    await editorCatalogue.ready;
    if (run.signal.aborted) return;
    editor.reset();
    recordState.value = openItem?.state || managementState.value;
    await editorCatalogue.load(String((openItem ? openItem.city_id : managementCity.value) || ""));
    if (run.signal.aborted) return;
    recordCity.required = mode === "add" || Boolean(openItem.city_id);
    input("name").required = !isAccident;
    input("description").required = isAccident && (mode === "add" || Boolean(openItem.description));
    input("severity").required = isAccident;
    input("severity").replaceChildren(new Option("Choose recorded severity", ""),
      ...CLASSES.filter(([id]) => id !== "Unknown" || openItem?.severity === "Unknown")
        .map(([id, title]) => new Option(id === "Unknown" ? title : `${id} ${title}`, id)));
    $("record-name").hidden = isAccident;
    $("route-validation-note").hidden = isAccident;
    document.querySelectorAll(".accident-field").forEach(field => { field.hidden = !isAccident; });
    $("source-reference").hidden = !isAccident || mode !== "add";
    if (openItem) for (const [key, value] of Object.entries(formOriginal(openItem))) {
      if (key !== "state" && key !== "city_id") input(key).value = value ?? "";
    }
    editor.hidden = false;
    suggestion(openItem, isAccident);
  } catch (error) {
    if (!run.signal.aborted) $("dialog-status").textContent = error.message;
  }
}

function showDetail(record, isAccident) {
  const details = html("dl");
  const lines = {"State and city": `${record.state} · ${record.city || "Unassigned"}`,
    "Coordinates": `${record.latitude}, ${record.longitude}`, "Version": record.version,
    "Source": record.source_name, "Source ID": record.source_id, "Created": record.created_at,
    "Last modified": record.updated_at, "Record status": "Active", "Actor kind": record.change_actor || "Recorded source"};
  if (isAccident) Object.assign(lines, {"Recorded severity": record.severity, "Original severity": record.original_severity,
    "Occurrence": record.occurred_at, "Source timezone": record.source_timezone, "Road": record.street,
    "Weather": record.weather_condition, "Source reference": record.source_reference, "Description": record.description});
  else Object.assign(lines, {"Location": record.name, "Routing eligibility": routingName(record.routing),
    "Snap distance": record.snap_distance_m == null ? null : `${record.snap_distance_m.toFixed(1)} m`});
  for (const [label, value] of Object.entries(lines)) details.append(html("dt", label), html("dd", value ?? "Unavailable"));
  $("record-detail").append(details);
}

async function save(method, data) {
  if (!writable) return;
  const button = method === "DELETE" ? $("confirm-delete") : $("save-record");
  if (button.disabled) return;
  button.disabled = true;
  $("dialog-status").textContent = "Saving…";
  try {
    const result = await api(`/government/${entity}${method === "POST" ? "" : `/${openItem.id}`}`, {
      method, body: JSON.stringify(data), headers: {"Content-Type": "application/json"},
    });
    dialog.close();
    announceRevision();
    changed(result.revision);
    await loadRows();
    status.textContent = `Record ${method === "DELETE" ? "removed from active data" : "saved"} · revision ${result.revision}`;
  } catch (error) {
    $("dialog-status").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}
