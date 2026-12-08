"""End-to-end form and navigation on the isolated MySQL server."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright
import pytest

from backend.config import ROOT
from backend.database.connection import transaction
from backend.security.auth import PASSWORDS


@contextmanager
def web_server(settings):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, PK_DB_NAME=settings.database, PK_DB_USER=settings.username,
               PK_DB_PASSWORD=settings.password, PK_ENV="test")
    with subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(port)],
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
    password = secrets.token_urlsafe(24)
    user = "browser-" + secrets.token_hex(6)
    with transaction(test_database) as db:
        db.execute("INSERT INTO government_users (username,password_hash,role_code) VALUES (%s,%s,'viewer')",
                   (user, PASSWORDS.hash(password)))
        user_id = db.lastrowid
    try:
        with web_server(test_database) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
            yield browser, url, user, password
            browser.close()
    finally:
        with transaction(test_database) as db:
            db.execute("DELETE FROM government_sessions WHERE user_id=%s", (user_id,))
            db.execute("DELETE FROM audit_logs WHERE actor_id=%s", (user_id,))
            db.execute("DELETE FROM government_users WHERE id=%s", (user_id,))


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_portals_in_chromium(browser_run, tmp_path, width, height):
    browser, url, user, password = browser_run
    output = Path(os.getenv("PK_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    page = context.new_page()

    def capture(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / f"{name}-{width}.png", animations="disabled")

    try:
        page.goto(url)
        expect(page.get_by_role("heading", level=1)).to_have_text("Road safety, informed by history")
        capture("landing")
        page.get_by_role("link", name="Open Citizen Portal").click()
        expect(page.get_by_role("heading", level=1)).to_have_text("Citizen Portal")
        capture("citizen")
        page.get_by_role("link", name="Government", exact=True).click()
        expect(page.get_by_role("heading", level=2)).to_have_text("Staff sign-in")
        capture("government")
        page.get_by_label("Username").fill(user)
        page.get_by_label("Password").fill("wrong-secret")
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("status")).to_have_text("Invalid username or password.")
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("heading", level=2)).to_have_text("Government Viewer")
        expect(page.get_by_text("The accident dataset is pending.")).to_be_visible()
        capture("government-signed-in")
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("status")).to_have_text("Signed out.")
    finally:
        context.close()
