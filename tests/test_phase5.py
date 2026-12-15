"""Final route, responsive and production-boundary verification."""
from dataclasses import replace
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import expect
import pymysql
import pytest

from backend.config import Settings
from backend.database.connection import transaction
from backend.main import create_app
from backend.ml.service import InferenceService, PREDICTION_BURST, PREDICTION_WINDOW_SECONDS
from backend.security.write_policy import WritePolicy
from test_citizen_browser import browser_pilot, choose
from test_government_browser import dashboard


def test_public_route_contract_and_mysql_write_denial():
    settings = replace(Settings.from_env(), write_policy=WritePolicy())
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8018", client=("127.0.0.1", 3210)) as client:
        schema = client.get("/api/v1/openapi.json").json()
        operations = {(method.upper(), path) for path, methods in schema["paths"].items() for method in methods
                      if method in ("post", "put", "patch", "delete")}
        root = "/api/v1/government"
        assert operations == {("POST", "/api/v1/routes/compare"), ("POST", "/api/v1/routing/compare"),
                              ("POST", "/api/v1/routing/journey"),
                              ("POST", "/api/v1/editor/login"), ("POST", "/api/v1/editor/logout"),
                              ("POST", "/api/v1/ml/predict"),
                              ("POST", root + "/accidents"), ("DELETE", root + "/accidents/{key}"),
                              ("PUT", root + "/accidents/{key}"), ("PATCH", root + "/accidents/{key}"),
                              ("POST", root + "/locations"), ("PATCH", root + "/locations/{key}"),
                              ("DELETE", root + "/locations/{key}")}
        assert not schema.get("components", {}).get("securitySchemes")
        for method, path in operations - {("POST", "/api/v1/routes/compare"), ("POST", "/api/v1/routing/compare"),
                                         ("POST", "/api/v1/routing/journey"),
                                         ("POST", "/api/v1/editor/login"), ("POST", "/api/v1/editor/logout")}:
            url = path.replace("{key}", "1")
            for endpoint in (url, url + "/"):
                assert client.request(method, endpoint, json={},
                                      headers={"Origin": "http://127.0.0.1:8018"}).status_code == 403
    statements = ["UPDATE accidents SET description=description WHERE 0", "DELETE FROM locations WHERE 0",
                  """INSERT INTO audit_logs (action,entity,details)
                     SELECT 'release_qa','test',JSON_OBJECT() WHERE 0""",
                  "UPDATE ml_fitted_history SET high_count=0 WHERE 0",
                  "UPDATE citizen_geographies SET name=name WHERE 0",
                  "DELETE FROM citizen_road_choices WHERE 0"]
    for sql in statements:
        with transaction(settings) as db, pytest.raises(pymysql.MySQLError) as denied:
            db.execute(sql)
        assert denied.value.args[0] in (1142, 1143)


def test_prediction_rate_window_is_bounded(monkeypatch):
    service = InferenceService(Settings.from_env())
    now = 100.
    monkeypatch.setattr("backend.ml.service.monotonic", lambda: now)
    for _ in range(PREDICTION_BURST):
        assert service.prediction_retry_after() == 0
    assert service.prediction_retry_after() == PREDICTION_WINDOW_SECONDS
    assert len(service.arrivals) == PREDICTION_BURST
    now += PREDICTION_WINDOW_SECONDS
    assert service.prediction_retry_after() == 0
    assert len(service.arrivals) == 1


def test_tablet_single_route_zero_history_and_populated_government(browser_pilot, tmp_path):
    browser, root = browser_pilot
    output = Path(os.getenv("PK_PHASE5_SCREENSHOTS", tmp_path))
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": 768, "height": 1024}, device_scale_factor=1)
    page = context.new_page()
    errors, failed = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: failed.append(response.url) if response.status >= 400 and "/api/" in response.url else None)
    try:
        page.goto(root)
        page.get_by_role("link", name="Open Citizen Portal").click()
        choose(page, ("CO", "Fort Collins", "City Park", "Mountain & Howes"))
        with page.expect_response(lambda r: r.url.endswith("/routing/journey") and r.ok) as compared:
            page.get_by_role("button", name="Find Routes").click()
        response = compared.value.json()
        assert response["status"] == "available" and len(response["routes"]) == 1
        route = response["routes"][0]
        assert route["distance_m"] > 0 and route["duration_s"] > 0 and route["color"] == "#1676c4"
        assert route["historical"]["total"] == 0 and route["historical"]["per_km"] == 0
        assert set(route["historical"]["percentages"].values()) == {0}
        expect(page.get_by_role("img", name="Severity distribution, 0 observations")).to_be_visible()
        expect(page.locator("#marker-list button")).to_have_count(0)
        for label in ("Fit", "Reset"):
            option = page.get_by_role("button", name=label, exact=False).first
            expect(option).to_be_enabled()
            option.click()
        if page.evaluate("'speechSynthesis' in window"):
            control = page.locator("#voice")
            expect(control).to_be_visible()
            control.check()
            expect(control).to_be_checked()
            control.uncheck()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / "fort-collins-single-tablet.png", full_page=True)
        page.get_by_role("link", name="Government", exact=True).click()
        summary = dashboard(page, "Florida", "Miami")
        assert summary["total"] == 3100
        page.get_by_role("button", name="Combined", exact=True).click()
        expect(page.get_by_role("button", name="Combined", exact=True)).to_have_attribute("aria-pressed", "true")
        table = page.get_by_role("region", name="Dataset table")
        table.focus()
        expect(table).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / "miami-combined-tablet.png", full_page=True)
        if os.getenv("PK_PHASE5_SCREENSHOTS"):
            (output / "single-route-tablet.json").write_text(json.dumps(
                {"route_count": 1, "route_distance_m": route["distance_m"], "route_duration_s": route["duration_s"],
                 "historical_observations": 0, "miami_total": 3100}) + "\n")
        assert not errors and not failed
    finally:
        context.close()
