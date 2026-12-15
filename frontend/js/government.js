import {watchRevision} from "./dataset.js";
import {setupAnalysis} from "./government-analysis.js";
import {setupManagement} from "./government-management.js";
import {setupEditor} from "./government-editor.js";

const label = document.querySelector("#revision");
const refreshAnalysis = setupAnalysis();
let displayed;
function show(revision) {
  label.textContent = revision == null ? "The accident dataset is pending." : `Dataset revision ${revision}`;
  if (revision !== displayed) {
    displayed = revision;
    refreshAnalysis(revision);
    return true;
  }
  return false;
}
const management = setupManagement(show, () => recheckRevision());
setupEditor(() => management.refreshCapability());
const recheckRevision = watchRevision(revision => { if (show(revision)) management.refresh(); }, () => {
  label.textContent = "Dataset revision temporarily unavailable.";
});
