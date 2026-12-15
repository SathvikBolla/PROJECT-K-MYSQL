"""End-to-end form and navigation on the isolated MySQL server."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright
import pytest

from backend.config import ROOT


@contextmanager
def web_server(settings, *, writable=False):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, PK_DB_NAME=settings.database, PK_DB_USER=settings.username,
               PK_DB_PASSWORD=settings.password, PK_ENV="test", PK_WRITE_MODE="disabled",
               PK_ML_ENABLED="1" if settings.ml_enabled else "0", PK_ML_ARTIFACTS=settings.ml_artifacts)
    if writable:
        env.update(PK_WRITE_MODE="local-demo", PK_WRITE_ORIGIN=url,
                   PK_WRITER_USER=settings.writer_username, PK_WRITER_PASSWORD=settings.writer_password)
    with subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--no-proxy-headers", "--port", str(port)],
                          cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            deadline = monotonic() + 10
            while monotonic() < deadline:
                try:
                    if httpx.get(url + "/api/v1/ready", timeout=1).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(.15)
            else:
                pytest.fail("Isolated FastAPI test server never became ready")
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.fixture(scope="module")
def browser_run(test_database):
    with web_server(test_database) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        yield browser, url
        browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_portals_in_chromium(browser_run, tmp_path, width, height):
    browser, url = browser_run
    output = Path(os.getenv("PK_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    page = context.new_page()

    def capture(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / f"{name}-{width}.png", animations="disabled")

    requests = []
    page.on("request", lambda request: requests.append(request))
    try:
        for path, title in (("/citizen", "Citizen Portal"), ("/government", "Government Portal")):
            response = page.goto(url + path)
            assert response.status == 200 and page.url == url + path
            expect(page.get_by_role("heading", level=1)).to_have_text(title)
            assert page.locator('form[action*="auth"], form[action*="login"], form[action*="register"], input[type=password]:visible, input[autocomplete=username]').count() == 0
            assert page.get_by_text("Sign in", exact=True).count() == 0
        with page.expect_response(lambda response: response.url.endswith("/dataset-revision")) as revision:
            page.goto(url)
            expect(page.get_by_role("heading", level=1)).to_have_text("Road safety, informed by history")
            capture("landing")
            page.get_by_role("link", name="Open Citizen Portal").click()
            expect(page.get_by_role("heading", level=1)).to_have_text("Citizen Portal")
            capture("citizen")
            page.get_by_role("link", name="Government", exact=True).click()
            expect(page.get_by_role("heading", name="Historical Spatial Dashboard", exact=True)).to_be_visible()
        assert revision.value.ok
        expect(page.locator("#revision")).to_have_text("The accident dataset is pending.")
        capture("government")
        assert not any("authorization" in request.headers or "/auth/" in request.url for request in requests)
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert context.cookies() == []
    finally:
        context.close()
