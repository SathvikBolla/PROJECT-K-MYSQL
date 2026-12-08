const revision = document.querySelector("#revision");

async function showRevision() {
  revision.textContent = "Loading dataset revision…";
  try {
    const response = await fetch("/api/v1/government/dataset-revision", { credentials: "omit" });
    if (!response.ok) throw new Error();
    const data = await response.json();
    revision.textContent = data.revision === null ? "The accident dataset is pending." : `Dataset revision ${data.revision}`;
  } catch {
    revision.textContent = "Dataset revision is temporarily unavailable.";
  }
}

showRevision();
