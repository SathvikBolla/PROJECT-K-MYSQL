import {api, setEditorCsrf} from "./dataset.js";

export function setupEditor(onChange) {
  const form = document.getElementById("editor-login");
  const panel = document.getElementById("editor-access");
  const password = document.getElementById("editor-password");
  const logout = document.getElementById("editor-logout");
  const status = document.getElementById("editor-session-status");
  let wasAuthenticated = false;

  async function refresh() {
    try {
      const session = await api("/editor/session");
      panel.hidden = !session.available;
      setEditorCsrf(session.csrf_token);
      form.hidden = session.authenticated;
      logout.hidden = !session.authenticated;
      status.textContent = session.authenticated ?
        `Editor access active until ${new Date(session.expires_at * 1000).toLocaleTimeString()}.` :
        wasAuthenticated ? "Editor session expired. Sign in again to make changes." :
          "Public viewing is available. Sign in to edit records or request predictions.";
      wasAuthenticated = session.authenticated;
      await onChange();
    } catch (error) {
      setEditorCsrf(null);
      if (error.status === 404) panel.hidden = true;
      else status.textContent = error.message;
      await onChange();
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    status.textContent = "Checking editor access…";
    try {
      const session = await api("/editor/login", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({password: password.value})});
      password.value = "";
      setEditorCsrf(session.csrf_token);
      await refresh();
    } catch (error) {
      password.value = "";
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  logout.addEventListener("click", async () => {
    logout.disabled = true;
    try {
      await api("/editor/logout", {method: "POST"});
      setEditorCsrf(null);
      wasAuthenticated = false;
      await refresh();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      logout.disabled = false;
    }
  });

  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  setInterval(() => { if (!document.hidden && wasAuthenticated) refresh(); }, 60000);
  refresh();
  return refresh;
}
