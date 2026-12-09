import {watchRevision} from "./dataset.js";
import {setupAnalysis} from "./government-analysis.js";
import {setupManagement} from "./government-management.js";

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
const refreshManagement = setupManagement(show, () => recheckRevision());
const recheckRevision = watchRevision(revision => { if (show(revision)) refreshManagement(); }, () => {
  label.textContent = "Dataset revision temporarily unavailable.";
});
