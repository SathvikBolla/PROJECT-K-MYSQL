"""Populated desktop/mobile verification against a live FastAPI and MySQL demo."""
import json
import os
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect, sync_playwright
import pytest

from test_browser import web_server
from test_citizen_browser import choose, PILOTS
from test_government import coordinate_candidates, demo_settings, fixtures


@pytest.fixture(scope="module")
def live_demo(demo_settings):
    with web_server(demo_settings, writable=True) as root, sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        yield root, browser
        browser.close()


def select(page, selector, label):
    field = page.locator(selector)
    expect(field.locator("option").filter(has_text=label).first).to_be_attached(timeout=12000)
    field.select_option(label=label)


def dashboard(page, state, city):
    select(page, "#dashboard-state", state)
    select(page, "#dashboard-city", city)
    with page.expect_response(lambda r: "/government/severity?" in r.url) as result:
        page.get_by_role("button", name="Load City").click()
    assert result.value.ok
    expect(page.locator("#viewport-status")).to_contain_text("viewport observations", timeout=15000)
    return result.value.json()


def screenshot(page, base, name, canvas=False):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if canvas:
        page.locator("#gov-map").scroll_into_view_if_needed()
    page.screenshot(path=base / (name + ".png"), animations="disabled", full_page=not canvas)


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_populated_map_and_read_only(demo_settings, tmp_path, width, height):
    output = Path(os.getenv("PK_PHASE3_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    with web_server(demo_settings) as root, sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        page = browser.new_page(viewport={"width": width, "height": height})
        errors, failed = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("response", lambda r: failed.append((r.status, r.url)) if r.status >= 400 and "/api/" in r.url else None)
        try:
            assert page.goto(root + "/government").ok
            expect(page.get_by_role("heading", level=1)).to_have_text("Government Portal")
            assert page.locator("main > section.gov-section").count() == 3
            expect(page.locator("#editor-access")).to_be_hidden()
            assert page.locator('input[type="password"]:visible').count() == 0
            expect(page.locator("#add-record")).to_be_hidden()
            expect(page.locator("#write-status")).to_contain_text("Viewing is public")
            data = dashboard(page, "Florida", "Miami")
            assert data["total"] > 0
            expect(page.locator("#summary-total")).to_have_text(f"{data['total']:,}")
            expect(page.get_by_role("img", name=f"Severity distribution, {data['total']} observations")).to_be_visible()
            expect(page.locator("#map-source")).to_contain_text("Natural Earth", timeout=12000)
            screenshot(page, output, f"miami-density-{width}")
            page.get_by_role("button", name="Severity", exact=True).click()
            overlay = page.locator("#gov-overlay")
            severity_pixels = overlay.evaluate("node => node.toDataURL()")
            s1 = page.get_by_role("checkbox", name="S1 Low")
            s1.uncheck()
            assert overlay.evaluate("node => node.toDataURL()") != severity_pixels
            assert page.get_by_role("checkbox", name="S2 Moderate").is_checked()
            s1.check()
            screenshot(page, output, f"miami-severity-{width}", canvas=True)
            page.get_by_role("button", name="Combined", exact=True).click()
            expect(page.get_by_role("button", name="Combined", exact=True)).to_have_attribute("aria-pressed", "true")
            assert overlay.evaluate("node => node.toDataURL()") != severity_pixels
            screenshot(page, output, f"miami-combined-{width}", canvas=True)
            timings = {}
            for action, perform in (("zoom", lambda: page.get_by_role("button", name="Zoom in").click()),
                                    ("pan", lambda: overlay.press("ArrowRight"))):
                started = perf_counter()
                with page.expect_response(lambda r: "/government/spatial?" in r.url) as response:
                    perform()
                assert response.value.ok
                page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                timings[action + "_response_and_render_ms"] = round((perf_counter() - started) * 1000, 1)
            page.get_by_text("Inspect visible cells by keyboard").click()
            page.locator("#cell-list button").first.click()
            expect(page.get_by_role("heading", name="Aggregated cell")).to_be_visible()
            expect(page.locator("#cell-detail")).to_contain_text("observations")
            page.get_by_role("button", name="Close cell details").click()
            page.get_by_role("link", name="Dataset Management", exact=True).click()
            select(page, "#manage-state", "Florida")
            select(page, "#manage-city", "Miami")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("#record-rows tr")).to_have_count(25)
            page.get_by_role("button", name="Next", exact=True).click()
            expect(page.locator("#page-number")).to_have_text("Page 2")
            prior = page.locator("#record-rows tr").first.get_attribute("data-record-id")
            page.locator("#manage-search").fill(prior)
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("#page-number")).to_have_text("Page 1")
            page.get_by_role("button", name=f"View record {prior}", exact=True).click()
            expect(page.locator("#record-detail")).to_contain_text("Coordinates")
            page.get_by_role("button", name="Close record dialog").click()
            assert not errors and not failed, (errors, failed)
            if width == 390:
                page.route("**/assets/government-basemap.json",
                           lambda route: route.fulfill(status=200, body="invalid context"))
                page.reload()
                dashboard(page, "Florida", "Miami")
                expect(page.locator("#map-source")).to_contain_text("Basemap unavailable")
                page.locator("#dashboard-start").fill("1900-01-01")
                page.locator("#dashboard-end").fill("1900-01-01")
                expect(page.locator("#scope-status")).to_contain_text("No active observations")
                expect(page.locator("#summary-total")).to_have_text("0")
            if os.getenv("PK_PHASE3_SCREENSHOTS"):
                (output / f"miami-{width}-timing.json").write_text(json.dumps(timings) + "\n")
        finally:
            browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_browser_crud_refreshes_open_citizen(live_demo, tmp_path, fixtures, width, height):
    root, browser = live_demo
    output = Path(os.getenv("PK_PHASE3_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height})
    citizen, government = context.new_page(), context.new_page()
    errors, unexpected = [], []
    for page in (citizen, government):
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" and "409" not in msg.text else None)
        page.on("response", lambda r: unexpected.append((r.status, r.url))
                if r.status >= 400 and r.status != 409 and "/api/" in r.url else None)
    try:
        citizen.goto(root + "/citizen")
        choose(citizen, PILOTS[1])
        with citizen.expect_response(lambda r: r.url.endswith("/routing/journey")) as initial:
            citizen.get_by_role("button", name="Find Routes").click()
        route_data = initial.value.json()
        first = route_data["routes"][0]
        anchor = route_data["origin"]
        (lng, lat), (destination_lng, destination_lat) = coordinate_candidates(route_data["routes"])
        alternate_count = route_data["routes"][1]["historical"]["total"]
        original = first["historical"]["total"]
        government.goto(root + "/government")
        initial_scope = dashboard(government, "Illinois", "Chicago")
        expect(government.locator("#write-status")).to_contain_text("local-demo")
        government.get_by_role("button", name="Add Accident").click()
        select(government, "#record-state", "Illinois")
        select(government, "#record-city", "Chicago")
        modal = government.get_by_role("dialog")
        modal.get_by_label("Latitude").fill(str(lat))
        modal.get_by_label("Longitude").fill(str(lng))
        modal.get_by_label("Recorded severity").select_option("S3")
        description = "Phase 3 browser fixture <b>displayed literally</b>"
        modal.get_by_label("Description").fill(description)
        screenshot(government, output, f"chicago-create-dialog-{width}")
        token = fixtures()
        # Preserve the actual browser request and its server response, replacing only the
        # opaque retry key so the test fixture can be removed from the isolated schema.
        government.route("**/government/accidents", lambda route:
                         route.continue_(post_data=json.dumps({**route.request.post_data_json, "request_key": token}))
                         if route.request.method == "POST" else route.continue_())
        started = perf_counter()
        with citizen.expect_response(lambda r: r.url.endswith("/routing/journey") and r.ok, timeout=18000) as refreshed:
            with government.expect_response(lambda r: r.url.endswith("/government/accidents") and r.request.method == "POST") as result:
                modal.get_by_role("button", name="Save").click()
        assert result.value.status == 201, result.value.text()
        item = result.value.json()["item"]
        assert [route["historical"]["total"] for route in refreshed.value.json()["routes"]] == [original + 1, alternate_count + 1]
        refresh_ms = round((perf_counter() - started) * 1000, 1)
        expect(government.locator("#summary-total")).to_have_text(f"{initial_scope['total'] + 1:,}")
        expect(citizen.locator("#marker-list button")).to_have_count(original + 1)
        citizen.locator("#marker-list button").filter(has_text="S3").first.click()
        expect(citizen.get_by_role("region", name="Historical observation")).to_contain_text(description)
        assert citizen.get_by_role("region", name="Historical observation").locator("b").count() == 0
        citizen.get_by_role("button", name="Close observation").click()
        citizen.get_by_role("button", name="Start", exact=True).click()
        screenshot(citizen, output, f"chicago-synchronized-citizen-{width}")
        key = item["id"]
        government.get_by_role("button", name=f"Edit record {key}", exact=True).click()
        modal.get_by_label("Recorded severity").select_option("S2")
        with citizen.expect_response(lambda r: r.url.endswith("/routing/journey") and r.ok, timeout=18000):
            with government.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(f"/{key}")) as edited:
                modal.get_by_role("button", name="Save").click()
        assert edited.value.ok, edited.value.text()
        expect(citizen.locator("#dataset-notice")).to_contain_text("changed", ignore_case=True)
        expect(citizen.locator("#marker-list button")).to_have_count(original + 1)
        expect(citizen.locator("#marker-list button").filter(has_text="S3")).to_have_count(0)
        government.get_by_role("button", name=f"Edit record {key}", exact=True).click()
        modal.get_by_label("Latitude").fill(str(destination_lat))
        modal.get_by_label("Longitude").fill(str(destination_lng))
        with citizen.expect_response(lambda r: r.url.endswith("/routing/journey") and r.ok, timeout=18000) as moved:
            with government.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(f"/{key}")) as edit_coords:
                modal.get_by_role("button", name="Save").click()
        assert edit_coords.value.ok
        assert [route["historical"]["total"] for route in moved.value.json()["routes"]] == [original, alternate_count + 1]
        screenshot(government, output, f"chicago-management-{width}")
        government.get_by_role("button", name=f"Delete record {key}", exact=True).click()
        with government.expect_response(lambda r: r.request.method == "DELETE" and r.url.endswith(f"/{key}")) as removed:
            modal.get_by_role("button", name="Confirm removal").click()
        assert removed.value.ok
        expect(government.locator("#summary-total")).to_have_text(f"{initial_scope['total']:,}")
        government.get_by_role("button", name="Location catalogue").click()
        expect(government.get_by_role("button", name="Add Location")).to_be_visible()
        expect(government.locator("#record-head")).to_contain_text("Routing")
        screenshot(government, output, f"locations-{width}")
        government.get_by_role("button", name="Add Location").click()
        select(government, "#record-state", "Illinois")
        select(government, "#record-city", "Chicago")
        spot = "Phase 3 verified browser location"
        modal.get_by_label("Location name").fill(spot)
        modal.get_by_label("Latitude").fill(str(anchor["road_latitude"]))
        modal.get_by_label("Longitude").fill(str(anchor["road_longitude"]))
        place_key = fixtures()
        government.route("**/government/locations", lambda route:
                         route.continue_(post_data=json.dumps({**route.request.post_data_json, "request_key": place_key}))
                         if route.request.method == "POST" else route.continue_())
        with government.expect_response(lambda r: r.url.endswith("/government/locations")
                                        and r.request.method == "POST") as created:
            modal.get_by_role("button", name="Save").click()
        assert created.value.status == 201, created.value.text()
        place = created.value.json()["item"]
        assert place["routing"] == "validated"
        option = citizen.get_by_label("Pickup location", exact=True).locator("option").filter(has_text=spot)
        expect(option).to_have_count(1, timeout=16000)
        government.get_by_role("button", name=f"Edit record {place['id']}", exact=True).click()
        renamed = spot + " renamed"
        modal.get_by_label("Location name").fill(renamed)
        with government.expect_response(lambda r: r.request.method == "PATCH"
                                        and r.url.endswith(f"/locations/{place['id']}")) as edited_location:
            modal.get_by_role("button", name="Save").click()
        assert edited_location.value.ok and edited_location.value.json()["item"]["routing"] == "validated"
        option = citizen.get_by_label("Pickup location", exact=True).locator("option").filter(has_text=renamed)
        expect(option).to_have_count(1, timeout=16000)
        government.get_by_role("button", name=f"Deactivate record {place['id']}").click()
        with government.expect_response(lambda r: r.request.method == "DELETE"
                                        and r.url.endswith(f"/locations/{place['id']}")) as deactivated:
            modal.get_by_role("button", name="Confirm removal").click()
        assert deactivated.value.ok
        expect(option).to_have_count(0, timeout=16000)
        assert not errors and not unexpected, (errors, unexpected)
        if os.getenv("PK_PHASE3_SCREENSHOTS"):
            (output / f"chicago-{width}-timing.json").write_text(json.dumps(
                {"submitted_write_to_citizen_comparison_ms": refresh_ms}) + "\n")
    finally:
        context.close()
