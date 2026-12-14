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
                if "Medora" in query:
                    body = []
                elif query.startswith("Ferry"):
                    body = [location(ORIGIN, "Ferry Terminal", 1)]
                else:
                    body = [location(DESTINATION, "San Francisco City Hall", 2)]
            elif path.path.startswith("/route/v1/driving/"):
                endpoints = [tuple(map(float, value.split(","))) for value in path.path.rsplit("/", 1)[1].split(";")]
                body = payload(*endpoints)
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
        select(page, "City", "San Francisco")
        expect(page.locator("#journey-hint")).to_have_text("Choose or search for your pickup and destination.")
        for name, target in (("Ferry Terminal", "pickup"), ("San Francisco City Hall", "destination")):
            page.get_by_label(f"Search {target} location").fill(name)
            page.get_by_role("button", name=f"Search {target}", exact=True).click()
            expect(page.locator(f"#{target} option:checked")).to_contain_text(name)
        with page.expect_response(lambda response: response.url.endswith("/routing/journey")) as event:
            page.get_by_role("button", name="Find Routes").click()
        assert event.value.ok, event.value.text()
        expect(page.locator("#request-status")).to_have_text("2 routes found.")
        for text in ("coverage unverified", "pilot routing", "historical only", "no offline pilot graph"):
            assert text not in page.locator("body").inner_text().lower()
            assert text not in page.locator("#city").inner_text().lower()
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


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_optional_map_workflow_with_no_saved_or_historical_locations(leaflet_app, width, height):
    browser, url = leaflet_app
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 500)
    page.route("https://tiles.example.test/**", lambda route: route.fulfill(status=200, content_type="image/png", body=PNG))
    try:
        page.goto(url + "/citizen")
        page.get_by_label("State", exact=True).select_option("ND")
        select(page, "City", "Medora")
        expect(page.locator("#journey-hint")).to_have_text("Choose or search for your pickup and destination.")
        assert page.locator("#pickup option").count() >= 11
        page.get_by_label("Search pickup location").fill("No indexed place")
        page.get_by_role("button", name="Search pickup", exact=True).click()
        expect(page.locator("#pickup-status")).to_contain_text("No places found")
        canvas = page.locator("#map")
        for target, shift in (("pickup", -30), ("destination", 27)):
            page.get_by_role("button", name=f"Choose {target} on map", exact=True).click()
            box = canvas.bounding_box()
            position = {"x": box["width"]/2 + shift, "y": box["height"]/2 + shift}
            if width < 500:
                canvas.tap(position=position)
            else:
                canvas.click(position=position)
            expect(page.locator(f"#{target} option:checked")).to_contain_text("Map pin")
        with page.expect_response(lambda response: response.url.endswith("/routing/journey")) as planned:
            page.get_by_role("button", name="Find Routes", exact=True).click()
        result = planned.value.json()
        assert planned.value.ok and result["provider"] == "osrm" and result["routes"]
        assert result["origin"]["source_name"] == "Map selection"
        expect(page.get_by_role("img", name="Severity distribution, 0 observations")).to_be_visible()
        page.get_by_role("button", name="Start", exact=True).click()
        expect(page.locator("#simulation-status")).to_contain_text("Playing")
    finally:
        page.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_rural_and_historical_city_route_by_dropdown_only(leaflet_app, width, height):
    browser, url = leaflet_app
    page = browser.new_page(viewport={"width": width, "height": height})
    page.route("https://tiles.example.test/**", lambda route: route.fulfill(status=200, content_type="image/png", body=PNG))
    outbound_search = []
    page.on("request", lambda request: outbound_search.append(request.url) if "/routing/places?" in request.url else None)
    try:
        page.goto(url + "/citizen")
        for state, city, requires_history in (("ND", "Medora", False), ("OR", "Portland", True)):
            page.get_by_label("State", exact=True).select_option(state)
            with page.expect_response(lambda r: "/routing/geography/locations?" in r.url) as request:
                select(page, "City", city)
            expect(page.locator("#journey-hint")).to_have_text("Choose or search for your pickup and destination.")
            options = request.value.json()["items"]
            assert len(options) >= 10
            assert all(-85 < i["latitude"] < 85 and -180 < i["longitude"] < 180 for i in options)
            assert any(i["id"].startswith("hist:") for i in options) == requires_history
            assert page.locator("#pickup option").count() == len(options) + 1
            assert page.locator("#destination option").count() == len(options) + 1
            assert page.locator("#pickup").input_value() == page.locator("#destination").input_value() == ""
            pickup, destination = options[0], options[5]
            page.get_by_label("Pickup location", exact=True).select_option(pickup["id"])
            page.get_by_label("Destination location", exact=True).select_option(destination["id"])
            with page.expect_response(lambda r: r.url.endswith("/routing/journey")) as planned:
                page.get_by_role("button", name="Find Routes", exact=True).click()
            assert planned.value.ok, planned.value.text()
            result = planned.value.json()
            assert result["provider"] == "osrm" and result["routes"]
            for response, choice in ((result["origin"], pickup), (result["destination"], destination)):
                assert (response["id"], response["latitude"], response["longitude"]) == (
                    choice["id"], choice["latitude"], choice["longitude"])
            expect(page.locator("#tile-basemap .leaflet-tile-loaded").first).to_be_attached()
            expect(page.get_by_role("img", name="Severity distribution", exact=False)).to_be_visible()
        assert outbound_search == []
    finally:
        page.close()


def test_switching_city_aborts_stale_location_request(leaflet_app):
    browser, url = leaflet_app
    page = browser.new_page()
    pending = []
    try:
        page.route("**/geography/locations?*3851900*", lambda request: pending.append(request))
        page.goto(url + "/citizen")
        page.get_by_label("State", exact=True).select_option("ND")
        with page.expect_request(lambda r: "3851900" in r.url and "/locations" in r.url):
            select(page, "City", "Medora")
        expect(page.locator("#pickup")).to_be_disabled()
        page.get_by_label("State", exact=True).select_option("OR")
        select(page, "City", "Portland")
        expect(page.locator("#journey-hint")).to_have_text("Choose or search for your pickup and destination.")
        assert len(pending) == 1
        before = page.locator("#pickup option").all_text_contents()
        pending[0].fulfill(status=200, json={"total": 2, "next_offset": None, "latitude": 46.9, "longitude": -103.5,
                                            "items": [{"id": 40, "label": "Stale North Dakota location"}]})
        expect(page.locator("#pickup option")).to_have_text(before)
        expect(page.locator("#destination option")).to_have_text(
            ["Choose a destination", *before[1:]])
    finally:
        page.close()
