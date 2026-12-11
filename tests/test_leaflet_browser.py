"""Chromium restoration checks with controlled provider and raster fixtures."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
import pytest

from backend.config import Settings
from test_browser import web_server
from test_citizen_browser import select
from test_government_browser import dashboard
from test_online_routing import DESTINATION, ORIGIN, location, payload

# A minimal valid image tests real Leaflet loading and fallback without scraping tiles.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000d4944415408d763f8cfc0f01f00050001ff89993d1d0000000049454e44ae426082")


@contextmanager
def local_provider():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == "/search":
                query = parse_qs(path.query)["q"][0]
                body = ([location(ORIGIN, "Ferry Terminal", 1)] if query.startswith("Ferry")
                        else [location(DESTINATION, "San Francisco City Hall", 2)])
            elif path.path.startswith("/route/v1/driving/"):
                body = payload()
            else:
                self.send_error(404)
                return
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def leaflet_app():
    with local_provider() as provider, pytest.MonkeyPatch.context() as patch:
        for key, value in {"PK_OSRM_URL": provider, "PK_PLACE_SEARCH_URL": provider, "PK_PROVIDER_PACE": "0",
                           "PK_TILE_URL": "https://tiles.example.test/{z}/{x}/{y}.png"}.items():
            patch.setenv(key, value)
        with web_server(Settings.from_env()) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
            yield browser, url
            browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844), (768, 1024)])
def test_online_search_and_route_with_leaflet_and_government_failure_fallback(leaflet_app, width, height):
    browser, url = leaflet_app
    page = browser.new_page(viewport={"width": width, "height": height})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://tiles.example.test/**", lambda route: route.fulfill(status=200, content_type="image/png", body=PNG))
    try:
        assert page.goto(url + "/citizen").ok
        page.get_by_label("State", exact=True).select_option("CA")
        select(page, "City", "San Francisco ·")
        expect(page.locator("#coverage")).to_contain_text("Online coverage is unverified")
        for name, action in (("Ferry Terminal", "Use as pickup"), ("San Francisco City Hall", "Use as destination")):
            box = page.get_by_label("Street, station, university or landmark")
            box.fill(name)
            page.get_by_role("button", name="Search places online").click()
            expect(page.locator("#online-place-results")).to_contain_text(name)
            expect(page.locator("#online-place-results")).to_contain_text("Nominatim-compatible search")
            page.get_by_role("button", name=action).click()
        with page.expect_response(lambda response: response.url.endswith("/routing/compare")) as event:
            page.get_by_role("button", name="Find routes").click()
        assert event.value.ok, event.value.text()
        expect(page.locator("#route-note")).to_contain_text("Departure time and live traffic do not affect")
        expect(page.locator("#map-shell")).to_have_class("map-shell tiles-drawn")
        assert page.evaluate("window.L.version") == "1.9.4"
        tiles = page.locator("#tile-basemap .leaflet-tile-loaded")
        assert tiles.count() > 0
        route2 = page.get_by_role("button", name="Route 2", exact=False)
        route2.click()
        expect(route2).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("img", name="Severity distribution", exact=False)).to_be_visible()
        page.get_by_role("button", name="Start", exact=True).click()
        expect(page.locator("#simulation-status")).to_contain_text("Playing")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.unroute("https://tiles.example.test/**")
        page.route("https://tiles.example.test/**", lambda route: route.abort())
        page.get_by_role("link", name="Government", exact=True).click()
        result = dashboard(page, "Florida", "Miami")
        assert result["total"] == 3100
        expect(page.locator("#map-source")).to_contain_text("Natural Earth")
        assert "tiles-drawn" not in page.locator("#gov-map").get_attribute("class")
        assert page.locator("#gov-tile-basemap.leaflet-container").count() == 1
        for mode in ("Density", "Severity", "Combined"):
            button = page.get_by_role("button", name=mode, exact=True)
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        page.close()
