"""Start the hardened port 8018 profile and its single free ngrok endpoint."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
from socket import create_connection
import subprocess
import sys
from tempfile import gettempdir
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from backend.config import ROOT
from scripts.editor_secrets import load_editor_config, load_editor_password

LOCAL = "http://127.0.0.1:8018"
AGENT = "http://127.0.0.1:4040/api/tunnels"
OPENER = build_opener(ProxyHandler({}))
PRIVATE_PATHS = ("/docs", "/redoc", "/api/v1/openapi.json", "/.env", "/.env.phase3-demo",
                 "/.git/HEAD", "/data/", "/backend/config.py")
WRITES = (("/api/v1/government/accidents", "dataset_writes_disabled"),
          ("/api/v1/government/locations", "dataset_writes_disabled"),
          ("/api/v1/ml/predict", "prediction_forbidden"))


def http(url, *, post=False):
    request = Request(url, data=b"{}" if post else None, headers={"Content-Type": "application/json"})
    try:
        response = OPENER.open(request, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        body = json.load(response) if response.headers.get_content_type() == "application/json" else None
        return response.status, body


def json_request(path, *, method="GET", body=None, headers=None):
    values = {"Content-Type": "application/json", **(headers or {})}
    request = Request(LOCAL + path, data=json.dumps(body).encode() if body is not None else None,
                      headers=values, method=method)
    try:
        response = OPENER.open(request, timeout=60)
    except HTTPError as error:
        response = error
    with response:
        payload = json.load(response) if response.headers.get_content_type() == "application/json" else None
        return response.status, payload, response.headers


def check_public():
    status, capability = http(LOCAL + "/api/v1/government/write-capability")
    if status != 200 or capability not in ({"enabled": False, "mode": "disabled"},
                                            {"enabled": False, "mode": "editor-session"}):
        raise RuntimeError("Anonymous Government writes must be disabled.")
    for path in PRIVATE_PATHS:
        if http(LOCAL + path)[0] != 404:
            raise RuntimeError(f"Public preflight unexpectedly exposes {path}.")
    for path, code in WRITES:
        status, body = http(LOCAL + path, post=True)
        if status != 403 or not body or body.get("code") != code:
            raise RuntimeError(f"Public preflight did not reject {path}.")
    if capability["mode"] == "editor-session":
        config = load_editor_config()
        origin = config["origin"]
        status, session, headers = json_request("/api/v1/editor/login", method="POST",
            body={"password": load_editor_password()}, headers={"Origin": origin})
        if status != 200 or not session or not session.get("authenticated"):
            raise RuntimeError("The configured editor password did not establish a session.")
        cookie = headers.get("Set-Cookie", "").split(";", 1)[0]
        if not cookie.startswith("__Host-project-k-editor=") or not session.get("csrf_token"):
            raise RuntimeError("The editor session cookie or CSRF token is missing.")
        status, allowed, _ = json_request("/api/v1/government/write-capability",
                                           headers={"Cookie": cookie})
        if status != 200 or allowed != {"enabled": True, "mode": "editor-session"}:
            raise RuntimeError("Authenticated Government editing is unavailable.")
        edit_headers = {"Cookie": cookie, "Origin": origin, "X-CSRF-Token": session["csrf_token"]}
        for path in ("/api/v1/government/accidents", "/api/v1/government/locations",
                     "/api/v1/ml/predict"):
            status, body, _ = json_request(path, method="POST", body={}, headers=edit_headers)
            if status != 422 or not body or body.get("code") != "invalid_request":
                raise RuntimeError(f"Authenticated request did not reach validation: {path}.")
        status, _, _ = json_request("/api/v1/government/accidents", method="POST", body={},
                                    headers={"Cookie": cookie, "Origin": origin})
        if status != 403:
            raise RuntimeError("An editor write without CSRF protection was not denied.")
        status, model, _ = json_request("/api/v1/ml/model", headers={"Cookie": cookie})
        if status != 200 or not model or not model.get("prediction_ready"):
            raise RuntimeError("Authenticated model prediction is unavailable.")
        status, _, _ = json_request("/api/v1/editor/logout", method="POST", body={},
                                    headers={"Cookie": cookie, "Origin": origin,
                                             "X-CSRF-Token": session["csrf_token"]})
        if status != 200:
            raise RuntimeError("Editor logout preflight failed.")
        status, after, _ = json_request("/api/v1/government/write-capability", headers={"Cookie": cookie})
        if status != 200 or after != {"enabled": False, "mode": "editor-session"}:
            raise RuntimeError("Editor session remained active after logout.")


def public_url():
    status, body = http(AGENT)
    if status != 200 or not body or not body["tunnels"]:
        return None
    tunnels = body["tunnels"]
    if len(tunnels) != 1 or tunnels[0]["config"]["addr"] not in {LOCAL, "http://localhost:8018"}:
        raise RuntimeError("Expected one ngrok endpoint forwarding exclusively to port 8018.")
    url = tunnels[0]["public_url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith((".ngrok-free.dev", ".ngrok-free.app")):
        raise RuntimeError("Expected an assigned ngrok Free HTTPS development domain.")
    return url


def wait_for(process, check, failure, seconds=40):
    deadline = monotonic() + seconds
    while process.poll() is None and monotonic() < deadline:
        try:
            if result := check():
                return result
        except (OSError, URLError):
            pass
        sleep(.5)
    raise RuntimeError(failure)


def fail_if_listening(port):
    try:
        probe = create_connection(("127.0.0.1", port), timeout=1)
    except ConnectionRefusedError:
        return
    with probe:
        raise RuntimeError(f"Port {port} is already in use. Stop its existing process before starting another.")


@contextmanager
def running(*command, quiet=False):
    options = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if quiet else {}
    with subprocess.Popen(command, cwd=ROOT, start_new_session=True, **options) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    lock_path = Path(gettempdir()) / f"project-k-ngrok-{os.getuid()}.lock"
    handle = os.open(lock_path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(handle, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("The Project K ngrok launcher is already running.") from None
        fail_if_listening(8018)
        fail_if_listening(4040)
        if subprocess.run(("pgrep", "-x", "ngrok"), stdout=subprocess.DEVNULL, check=False).returncode == 0:
            raise RuntimeError("An ngrok agent is already running. Stop it before starting the Project K tunnel.")
        subprocess.run(("docker", "compose", "up", "-d", "--no-build", "--no-recreate", "--pull", "never", "mysql"),
                       cwd=ROOT, check=True)
        with running(sys.executable, "-m", "scripts.serve_local", "editor", "--public-tunnel") as app:
            wait_for(app, lambda: http(LOCAL + "/api/v1/ready")[0] == 200, "Port 8018 failed the MySQL startup checks.")
            check_public()
            print("Authenticated editor profile passed security preflight.", flush=True)
            with running("ngrok", "http", "8018", "--inspect=false", quiet=True) as agent:
                url = wait_for(agent, public_url, "ngrok startup failed. Check the Free account and private authtoken setup.")
                if url != load_editor_config()["origin"]:
                    raise RuntimeError("The assigned ngrok URL differs from the configured editor HTTPS origin.")
                print(f"Project K is online at {url}\nPress Ctrl+C to stop the tunnel and public app.", flush=True)
                while app.poll() is None and agent.poll() is None:
                    sleep(1)
                raise RuntimeError("The public app or ngrok agent stopped.")


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped the public Project K session.")
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None
