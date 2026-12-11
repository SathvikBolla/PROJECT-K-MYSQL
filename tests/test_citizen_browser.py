"""Browser checks use the operational catalogue read-only and a separate app process."""
import json
import os
import re
from time import perf_counter
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from backend.config import Settings
from test_browser import web_server

PILOTS = [
    ("CA", "Los Angeles", "Pershing Square", "7th Street/Metro Center"),
    ("IL", "Chicago", "North/Clybourn", "Quincy"),
    ("CO", "Fort Collins", "Mountain & Howes", "City Park"),
]


@pytest.fixture(scope="module")
def browser_pilot():
    with web_server(Settings.from_env()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        yield browser, url
        browser.close()


def select(page, label, prefix):
    field = page.get_by_label(label, exact=True)
    option = field.locator("option").filter(has_text=re.compile("^" + re.escape(prefix))).first
    expect(option).to_be_attached(timeout=12000)
    field.select_option(option.get_attribute("value"))


def choose(page, pilot):
    state, city, pickup, destination = pilot
    page.get_by_label("State", exact=True).select_option(state)
    select(page, "City", city)
    select(page, "Pickup location", pickup + " ·")
    select(page, "Destination location", destination + " ·")
    page.locator("#journey-options > summary").click()
    page.get_by_label("Optional departure in local time").fill("2026-12-09T12:00")


@pytest.mark.parametrize("width,height,pilot", [(width, height, p) for width, height in ((1440, 900), (390, 844)) for p in PILOTS])
def test_actual_pilot_route_browser(browser_pilot, tmp_path, width, height, pilot):
    browser, root = browser_pilot
    output = Path(os.getenv("PK_PHASE2_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    page = context.new_page()
    errors, network = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: network.append(response.url) if response.status >= 400
            and "/api/" in response.url else None)
    try:
        response = page.goto(root + "/citizen")
        assert response.ok and response.url.endswith("/citizen")
        expect(page.get_by_role("heading", level=1)).to_have_text("Citizen Portal")
        choose(page, pilot)
        with page.expect_response(lambda result: result.url.endswith("/routing/journey"), timeout=14000) as comparison:
            page.get_by_role("button", name="Find Routes").click()
        data = comparison.value.json()
        assert comparison.value.ok and data["status"] == "available"
        for route in data["routes"]:
            assert len(route["geometry"]["coordinates"]) >= 2
            assert route["historical"]["total"] == sum(route["historical"]["counts"].values())
        expect(page.get_by_text("Local street map", exact=True).or_(page.get_by_text("Zoom in to show more roads"))).to_be_visible(timeout=12000)
        expect(page.locator("#route-cards button")).to_have_count(len(data["routes"]))
        expect(page.get_by_role("img", name="Severity distribution", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        label = pilot[1].lower().replace(" ", "-")
        page.screenshot(path=output / f"{label}-{width}.png", full_page=True)
        if pilot[0] == "IL":
            alternate_point = page.locator("#map").evaluate("""canvas => {
              const bytes = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
              for (let y = 48; y < canvas.height - 24; y++) {
                for (let x = 10; x < canvas.width - 10; x++) {
                  const i = 4 * (y * canvas.width + x);
                  if (bytes[i] > 130 && bytes[i] < 180 && bytes[i+1] < 140 && bytes[i+2] > 175) return {x, y};
                }
              }
              return null;
            }""")
            assert alternate_point
            page.locator("#map").click(position=alternate_point)
            expect(page.get_by_role("button", name="Route 2", exact=False)).to_have_attribute("aria-pressed", "true")
        for index, route in enumerate(data["routes"], 1):
            card = page.get_by_role("button", name=f"Route {index}", exact=False)
            card.click()
            expect(card).to_have_attribute("aria-pressed", "true")
            expect(page.get_by_role("img", name=f"Severity distribution, {route['historical']['total']} observations")).to_be_visible()
        page.get_by_role("button", name="Route 1", exact=False).click()
        started = perf_counter()
        with page.expect_event("requestfinished", predicate=lambda request: "/map/roads?" in request.url,
                               timeout=10000) as zoomed:
            page.get_by_role("button", name="Zoom in").click()
        road_data = zoomed.value.response().json()
        assert road_data["items"]
        expect(page.locator("#map-status")).to_have_text("Zoom in to show more roads" if road_data["truncated"] else "Local street map")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        zoom_ms = (perf_counter() - started) * 1000
        canvas = page.locator("#map")
        canvas.focus()
        started = perf_counter()
        with page.expect_event("requestfinished", predicate=lambda request: "/map/roads?" in request.url,
                               timeout=10000):
            canvas.press("ArrowRight")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        metrics = {"zoom_to_response_and_frames_ms": round(zoom_ms, 1),
                   "keyboard_pan_to_response_and_frames_ms": round((perf_counter() - started) * 1000, 1)}
        if os.getenv("PK_PHASE2_SCREENSHOTS"):
            (output / f"{label}-{width}-timing.json").write_text(json.dumps(metrics, indent=2) + "\n")
        if pilot[0] == "IL":
            markers = page.locator("#marker-list button")
            expect(markers.first).to_be_visible()
            expect(page.get_by_role("button", name="Load more observations")).to_be_hidden()
            markers.first.click()
            expect(page.get_by_role("region", name="Historical observation")).to_be_visible()
            expect(page.get_by_text("Recorded severity:", exact=False)).to_be_visible()
            page.get_by_role("button", name="Close observation").click()
            original = data["routes"][0]["historical"]["total"]
            for key in ("S1 Low", "S2 Moderate", "S3 High", "Unknown"):
                page.get_by_role("checkbox", name=key, exact=True).uncheck()
            expect(markers).to_have_count(0)
            expect(page.get_by_role("img", name=f"Severity distribution, {original} observations")).to_be_visible()
            for key in ("S1 Low", "S2 Moderate"):
                page.get_by_role("checkbox", name=key).check()
            page.clock.install()
            page.get_by_role("button", name="Start", exact=True).click()
            page.clock.run_for(600)
            page.get_by_role("button", name="Pause", exact=True).click()
            progress = page.locator("#progress")
            paused = float(progress.get_attribute("value"))
            assert paused > 0
            page.clock.run_for(500)
            assert float(progress.get_attribute("value")) == paused
            page.get_by_role("button", name="Resume", exact=True).click()
            page.clock.run_for(3500)
            assert float(progress.get_attribute("value")) > paused
            page.clock.run_for(12000)
            expect(page.locator("#advisories")).to_contain_text("Historical observations nearby")
            if width == 1440:
                page.screenshot(path=output / "chicago-navigation-1440.png", full_page=True)
            page.get_by_role("button", name="Stop", exact=True).click()
            expect(page.locator("#simulation-status")).to_contain_text("Stopped")
            page.locator("#reset-sim").click()
            assert float(progress.get_attribute("value")) == 0
            page.get_by_role("button", name="Start", exact=True).click()
            page.clock.fast_forward(120000)
            expect(page.locator("#simulation-status")).to_contain_text("Destination reached")
            page.get_by_role("button", name="Route 2", exact=False).click()
            expect(page.locator("#simulation-status")).to_contain_text("Ready")
            assert float(progress.get_attribute("value")) == 0
        assert not errors and not network
    finally:
        context.close()


def test_ordinary_city_selection_duplicate_endpoint_and_network_error(browser_pilot):
    browser, root = browser_pilot
    page = browser.new_page()
    try:
        page.goto(root + "/citizen")
        page.get_by_label("State", exact=True).select_option("CA")
        select(page, "City", "Anaheim")
        expect(page.locator("#journey-hint")).to_have_text("Choose or search for your pickup and destination.")
        expect(page.get_by_role("button", name="Choose pickup on map")).to_be_enabled()
        expect(page.get_by_role("button", name="Find Routes")).to_be_disabled()
        select(page, "City", "Los Angeles")
        select(page, "Pickup location", "Pershing Square ·")
        select(page, "Destination location", "Pershing Square ·")
        expect(page.get_by_role("button", name="Find Routes")).to_be_disabled()
        select(page, "Destination location", "7th Street/Metro Center ·")
        page.route("**/routing/journey", lambda route: route.fulfill(
            status=503, json={"message": "Routing is temporarily unavailable"}))
        with page.expect_response(lambda result: result.url.endswith("/routing/journey")) as response:
            page.get_by_role("button", name="Find Routes").click()
        assert response.value.status == 503
        expect(page.get_by_text("Routing is temporarily unavailable")).to_be_visible()
    finally:
        page.close()
