import {api} from "./dataset.js";

export function setupPrediction(editor, city) {
  const panel = document.getElementById("ml-suggestion");
  const optional = document.getElementById("ml-extra");
  const status = document.getElementById("ml-status");
  const result = document.getElementById("ml-result");
  const button = document.getElementById("ml-predict");
  const fields = [...optional.querySelectorAll("[data-source]")];
  let imported, ready, pending;

  function resetRequest() {
    pending?.abort();
    pending = null;
  }

  panel.addEventListener("toggle", async () => {
    if (!panel.open || panel.hidden) return;
    resetRequest();
    const run = pending = new AbortController();
    status.textContent = "Checking model availability…";
    button.disabled = true;
    try {
      const model = await api("/ml/model", {signal: run.signal});
      if (run.signal.aborted) return;
      ready = model.prediction_ready;
      status.textContent = ready ?
        (imported ? "Available · uses the original imported source fields." :
          "Available · enter a local date and time, state, and coordinates. Optional source values may be left blank.") :
        "Prediction is unavailable in this deployment. You can still enter recorded severity.";
      button.disabled = !ready;
    } catch (error) {
      if (!run.signal.aborted) status.textContent = error.message;
    }
  });

  button.onclick = async () => {
    const read = name => editor.elements.namedItem(name).value;
    const latitude = read("latitude"), longitude = read("longitude");
    const features = {"Start_Time": read("occurred_at"), "State": read("state"),
      "Start_Lat": Number(latitude), "Start_Lng": Number(longitude)};
    if (!imported && (!features.Start_Time || !features.State || latitude === "" || longitude === "")) {
      result.textContent = "Prediction unavailable — insufficient model inputs.";
      return;
    }
    if (city.value) features.City = city.selectedOptions[0].text;
    if (read("street")) features.Street = read("street");
    for (const field of fields) if (field.value !== "") features[field.dataset.source] = field.valueAsNumber;
    const body = imported ? {accident_id: imported.id} : {features};
    resetRequest();
    const run = pending = new AbortController();
    button.disabled = true;
    result.textContent = "Computing prediction…";
    try {
      const prediction = await api("/ml/predict", {method: "POST", signal: run.signal,
        headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
      if (run.signal.aborted) return;
      const recorded = prediction.recorded_severity || read("severity");
      const recordedLabel = prediction.recorded_severity ? "Saved recorded severity" : "Recorded severity";
      const probabilities = prediction.raw_class_probabilities
        .map((value, position) => `S${prediction.class_order[position]} ${(value * 100).toFixed(1)}%`).join(" · ");
      result.textContent = `Predicted severity ${prediction.predicted_normalized_severity} (original class ${prediction.predicted_original_severity}). ` +
        (recorded ? `${recordedLabel} ${recorded}. ` : "") +
        `Raw class probabilities ${probabilities}. Model ${prediction.model_version}. ${prediction.input_limitations.join(" ")}`;
    } catch (error) {
      if (!run.signal.aborted) result.textContent = error.message;
    } finally {
      if (!run.signal.aborted) button.disabled = !ready;
    }
  };

  return (item, show) => {
    imported = item?.origin === "historical" ? item : null;
    resetRequest();
    ready = false;
    panel.open = false;
    panel.hidden = !show;
    optional.hidden = Boolean(imported);
    optional.open = false;
    button.disabled = true;
    status.textContent = "";
    result.textContent = "";
    for (const field of fields) field.value = "";
  };
}
