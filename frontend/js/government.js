const form = document.querySelector("#login");
const session = document.querySelector("#session");
const status = document.querySelector("#status");
const identity = document.querySelector("#identity");
const revision = document.querySelector("#revision");
const submit = form.querySelector("button");
const logout = document.querySelector("#logout");
const roleLabels = { viewer: "Government Viewer", editor: "Government Editor", administrator: "Government Administrator" };
let token;
let expiry;

async function request(path, options = {}) {
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`/api/v1/government${path}`, { ...options, headers, credentials: "omit" });
  if (!response.ok) {
    const error = new Error("Government service could not complete the request.");
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

function clearSession(message) {
  token = undefined;
  clearTimeout(expiry);
  session.hidden = true;
  form.hidden = false;
  form.elements.username.focus();
  status.textContent = message;
}

form.hidden = false;
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  status.textContent = "";
  submit.disabled = true;
  try {
    const login = await request("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: form.elements.username.value, password: form.elements.password.value }),
    });
    token = login.access_token;
    expiry = setTimeout(() => clearSession("Session expired. Sign in again."), login.expires_in * 1000);
    identity.textContent = roleLabels[login.user.role];
    form.hidden = true;
    session.hidden = false;
    identity.focus();
    revision.textContent = "Loading dataset revision…";
    try {
      const data = await request("/dataset-revision");
      revision.textContent = data.revision === null ? "The accident dataset is pending." : `Dataset revision ${data.revision}`;
    } catch (error) {
      if (error.status === 401) clearSession("Session expired. Sign in again.");
      else revision.textContent = "Dataset revision is temporarily unavailable.";
    }
  } catch (error) {
    if (error.status === 401) status.textContent = "Invalid username or password.";
    else if (error.status === 429) status.textContent = "Too many sign-in attempts. Try again in a minute.";
    else status.textContent = "Sign-in is temporarily unavailable.";
  } finally {
    form.elements.password.value = "";
    submit.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  logout.disabled = true;
  try {
    await request("/auth/logout", { method: "POST" });
    clearSession("Signed out.");
  } catch (error) {
    if (error.status === 401) clearSession("Session expired. Sign in again.");
    else status.textContent = "Sign-out is temporarily unavailable. Try again.";
  } finally {
    logout.disabled = false;
  }
});
