"""Chromium verification of both actual and disabled Government predictions."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
import pytest

from test_browser import web_server
from test_government import fixtures
from test_government_browser import dashboard, select
from test_ml import artifacts, demo_settings, model_settings, runtime_artifacts


@pytest.fixture(scope="module")
def ml_browser(model_settings, demo_settings):
    with web_server(model_settings, writable=True) as enabled, web_server(demo_settings) as public, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        yield enabled, public, browser
        browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_real_optional_prediction_and_manual_save(ml_browser, tmp_path, fixtures, width, height):
    enabled, public, browser = ml_browser
    output = Path(os.getenv("PK_PHASE4_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    errors, failed = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("response", lambda item: failed.append((item.status, item.url)) if item.status >= 400 and "/api/" in item.url else None)
    try:
        assert page.goto(public + "/citizen").ok
        expect(page.get_by_role("heading", name="Citizen Portal")).to_be_visible()
        assert page.goto(public + "/government").ok
        expect(page.get_by_role("heading", name="Government Portal")).to_be_visible()
        expect(page.locator("#record-rows tr").first).to_be_visible()
        page.locator("#record-rows tr").first.get_by_role("button", name="View record").click()
        page.get_by_text("Optional severity prediction", exact=True).click()
        expect(page.locator("#ml-status")).to_contain_text("unavailable in this deployment")
        expect(page.get_by_role("button", name="Predict Severity", exact=True)).to_be_disabled()
        page.screenshot(path=output / f"prediction-disabled-{width}.png", animations="disabled")

        assert page.goto(enabled + "/government").ok
        summary = dashboard(page, "Florida", "Miami")
        assert summary["total"] == 3100
        expect(page.locator("#write-status")).to_contain_text("local-demo")
        expect(page.locator("#record-rows tr").first).to_be_visible()
        page.locator("#record-rows tr").first.get_by_role("button", name="Edit record").click()
        dialog = page.get_by_role("dialog")
        field = dialog.get_by_role("combobox", name="Recorded severity", exact=True)
        expect(field).to_be_visible()
        recorded = field.input_value()
        operator_choice = "S1" if recorded == "S3" else "S3"
        field.select_option(operator_choice)
        dialog.get_by_text("Optional severity prediction", exact=True).click()
        button = dialog.get_by_role("button", name="Predict Severity", exact=True)
        expect(button).to_be_enabled(timeout=15000)
        with page.expect_response(lambda result: result.url.endswith("/ml/predict") and result.request.method == "POST") as response:
            button.click()
        assert response.value.ok, response.value.text()
        prediction = response.value.json()
        assert prediction["input_source"] == "original_imported_observation"
        assert prediction["recorded_severity"] == recorded
        assert prediction["predicted_normalized_severity"] != operator_choice
        expect(field).to_have_value(operator_choice)
        expect(dialog.locator("#ml-result")).to_contain_text("Predicted severity")
        expect(dialog.locator("#ml-result")).to_contain_text(f"Saved recorded severity {recorded}")
        expect(dialog.locator("#ml-result")).to_contain_text(prediction["model_version"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        dialog.locator("#ml-result").scroll_into_view_if_needed()
        page.screenshot(path=output / f"verified-prediction-{width}.png", animations="disabled")
        dialog.get_by_role("button", name="Close record dialog").click()

        page.get_by_role("button", name="Add Accident", exact=True).click()
        select(page, "#record-state", "Illinois")
        select(page, "#record-city", "Chicago")
        dialog.get_by_label("Latitude").fill("41.88")
        dialog.get_by_label("Longitude").fill("-87.63")
        dialog.get_by_label("Description").fill("Phase 4 isolated manual browser fixture")
        dialog.get_by_role("combobox", name="Recorded severity", exact=True).select_option("S2")
        dialog.get_by_text("Optional severity prediction", exact=True).click()
        expect(button).to_be_enabled()
        button.click()
        expect(dialog.locator("#ml-result")).to_contain_text("Prediction unavailable — insufficient model inputs.")
        token = fixtures()
        page.route("**/government/accidents", lambda route:
                   route.continue_(post_data=json.dumps({**route.request.post_data_json, "request_key": token}))
                   if route.request.method == "POST" else route.continue_())
        with page.expect_response(lambda result: result.request.method == "POST" and
                                  result.url.endswith("/government/accidents")) as saved:
            dialog.get_by_role("button", name="Save", exact=True).click()
        assert saved.value.status == 201 and saved.value.json()["item"]["severity"] == "S2"
        assert not errors and not failed, (errors, failed)
    finally:
        context.close()
