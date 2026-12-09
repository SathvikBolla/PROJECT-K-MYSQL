"""Exercise the actual FastAPI Swagger UI against an isolated MySQL demo."""
from dataclasses import replace
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from backend.database.connection import transaction
from test_browser import web_server
from test_government import ACTOR, GOV, chicago, demo_settings, fixtures


def execute(page, operations, method, path, status, *, params=None, body=None):
    block = page.locator(".opblock").filter(
        has=page.locator(f'.opblock-summary-path[data-path="{GOV}{path}"]')
    ).filter(has=page.get_by_text(method, exact=True))
    block.locator(".opblock-summary").click()
    block.get_by_role("button", name="Try it out", exact=True).click()
    for name, value in (params or {}).items():
        field = block.locator(f'tr[data-param-name="{name}"]')
        field.locator("input").fill(str(value))
    if body is not None:
        block.locator("textarea").fill(json.dumps(body, indent=2))
    actual_path = GOV + path
    if "{key}" in path:
        actual_path = actual_path.replace("{key}", str(params["key"]))
    with page.expect_response(lambda response: response.request.method == method
                              and urlsplit(response.url).path == actual_path) as event:
        block.get_by_role("button", name="Execute", exact=True).click()
    response = event.value
    data = response.json()
    assert response.status == status, (method, path, status, data)
    live = block.locator(".live-responses-table")
    expect(live.locator(".response-col_status:not(.col_header)")).to_have_text(str(status))
    if os.getenv("PK_TARGETED_SCREENSHOTS"):
        label = path.strip("/").replace("/{key}", "-detail")
        live.screenshot(path=Path(os.environ["PK_TARGETED_SCREENSHOTS"]) / f"{len(operations)+1:02}-{method.lower()}-{label}.png")
    operations.append({"method": method, "path": actual_path, "parameters": params, "status": status,
                       "profile": "public_read_only" if status == 403 else "protected_local_demo"})
    block.get_by_role("button", name="Cancel", exact=True).click()
    block.locator(".opblock-summary").click()
    return data


def verify_history(settings, entity, replies, actions):
    table = {"accident": "accidents", "location": "locations"}[entity]
    key = replies[0]["item"]["id"]
    revisions = [reply["revision"] for reply in replies]
    versions = list(range(1, len(replies) + 1))
    assert revisions == sorted(set(revisions))
    assert [reply["item"]["version"] for reply in replies] == versions
    assert all(reply["item"]["id"] == key and reply["item"]["revision_id"] == reply["revision"]
               and reply["item"]["change_actor"] == ACTOR for reply in replies)
    admin = replace(settings, username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    with transaction(admin) as db:
        db.execute(f"SELECT * FROM {table} WHERE id=%s", (key,))
        stored = db.fetchone()
        db.execute("""
            SELECT a.action, a.actor_id, a.revision_id, a.details, r.operation
            FROM audit_logs a JOIN dataset_revisions r ON a.revision_id=r.id
            WHERE a.entity=%s AND a.entity_id=%s ORDER BY a.id
        """, (entity, str(key)))
        rows = db.fetchall()
    assert stored["version"] == versions[-1] and stored["revision_id"] == revisions[-1]
    assert stored["change_actor"] == ACTOR
    assert [row["action"] for row in rows] == actions
    assert [row["operation"] for row in rows] == [f"{entity}_{action}" for action in actions]
    assert [row["revision_id"] for row in rows] == revisions
    for row, version in zip(rows, versions, strict=True):
        details = json.loads(row["details"])
        assert row["actor_id"] is None and details["actor_kind"] == ACTOR
        if version == 1:
            assert details["previous"] is None
        else:
            assert details["previous"]["version"] == version - 1
        assert details["updated"]["version"] == version
        assert details["updated"]["revision_id"] == row["revision_id"]
    return stored, {"actions": actions, "entity_versions": versions, "dataset_revisions": revisions,
                    "actor_kind": ACTOR, "entity_id": key}


def test_swagger_try_it_out_protected_crud_and_public_write_denial(demo_settings, fixtures):
    assert demo_settings.database == "project_k_mysql_demo"
    city = chicago(demo_settings)
    scope = {"state": "IL", "city_id": city}
    coords = {"latitude": 41.8924, "longitude": -87.6339}
    accident_fields = {**scope, **coords, "description": "Swagger QA fixture", "severity": "S1"}
    location_fields = {**scope, **coords, "name": "Swagger QA location"}
    accident_data = {**accident_fields, "request_key": fixtures()}
    location_data = {**location_fields, "request_key": fixtures()}
    operations = []
    with web_server(demo_settings, writable=True) as demo, web_server(demo_settings) as public, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("PK_BROWSER_EXECUTABLE"))
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        assert page.goto(demo + "/docs").ok
        expect(page.locator(".swagger-ui .opblock-summary-path").first).to_be_visible(timeout=20000)

        created = execute(page, operations, "POST", "/accidents", 201, body=accident_data)
        key = {"key": created["item"]["id"]}
        listed = execute(page, operations, "GET", "/accidents", 200, params={"q": accident_fields["description"]})
        assert key["key"] in [item["id"] for item in listed["items"]]
        detail = execute(page, operations, "GET", "/accidents/{key}", 200, params=key)
        assert detail == created["item"]
        replaced = execute(page, operations, "PUT", "/accidents/{key}", 200, params=key,
                           body={**accident_fields, "severity": "S2", "expected_version": 1})
        assert replaced["item"]["severity"] == "S2"
        patched = execute(page, operations, "PATCH", "/accidents/{key}", 200, params=key,
                          body={"severity": "S3", "description": "Swagger QA patched", "expected_version": 2})
        assert patched["item"]["severity"] == "S3"
        deleted = execute(page, operations, "DELETE", "/accidents/{key}", 200, params=key, body={"expected_version": 3})
        assert deleted["item"]["deleted_at"] is not None
        execute(page, operations, "GET", "/accidents/{key}", 404, params=key)

        place = execute(page, operations, "POST", "/locations", 201, body=location_data)
        location = {"key": place["item"]["id"]}
        listed = execute(page, operations, "GET", "/locations", 200, params={"q": location_fields["name"]})
        assert location["key"] in [item["id"] for item in listed["items"]]
        detail = execute(page, operations, "GET", "/locations/{key}", 200, params=location)
        assert detail == place["item"] and detail["active"]
        renamed = execute(page, operations, "PATCH", "/locations/{key}", 200, params=location,
                          body={"name": "Swagger QA renamed location", "expected_version": 1})
        assert renamed["item"]["name"] == "Swagger QA renamed location"
        deactivated = execute(page, operations, "DELETE", "/locations/{key}", 200, params=location,
                               body={"expected_version": 2})
        assert not deactivated["item"]["active"] and deactivated["item"]["deactivated_at"] is not None
        execute(page, operations, "GET", "/locations/{key}", 404, params=location)

        endpoints = (("POST", "/accidents", accident_data), ("PUT", "/accidents/{key}", {**accident_fields, "expected_version": 4}),
                     ("PATCH", "/accidents/{key}", {"severity": "S2", "expected_version": 4}),
                     ("DELETE", "/accidents/{key}", {"expected_version": 4}),
                     ("POST", "/locations", location_data),
                     ("PATCH", "/locations/{key}", {"name": "Denied", "expected_version": 3}),
                     ("DELETE", "/locations/{key}", {"expected_version": 3}))
        status_urls = ("/dataset-revision", "/audit-status")
        baseline = [page.request.get(public + GOV + endpoint).json() for endpoint in status_urls]
        assert page.goto(public + "/docs").ok
        expect(page.locator(".swagger-ui .opblock-summary-path").first).to_be_visible(timeout=20000)
        for method, path, body in endpoints:
            params = (key if "/accidents/" in path else location) if "{key}" in path else None
            denied = execute(page, operations, method, path, 403, params=params, body=body)
            assert denied["code"] == "dataset_writes_disabled"
        assert [page.request.get(public + GOV + endpoint).json() for endpoint in status_urls] == baseline
        context.close()
        browser.close()

    accident, accident_history = verify_history(demo_settings, "accident", [created, replaced, patched, deleted],
                                                ["create", "update", "update", "delete"])
    location_row, location_history = verify_history(demo_settings, "location", [place, renamed, deactivated],
                                                   ["create", "update", "deactivate"])
    assert accident["deleted_at"] is not None and accident["severity_code"] == "S3"
    assert accident["description"] == "Swagger QA patched"
    assert location_row["deactivated_at"] is not None and not location_row["active"]
    assert location_row["name"] == "Swagger QA renamed location"
    if os.getenv("PK_TARGETED_SCREENSHOTS"):
        report = {"schema": demo_settings.database, "operations": operations, "accident": accident_history,
                  "location": location_history, "public_revision_and_audit_unchanged": True}
        Path(os.environ["PK_TARGETED_SCREENSHOTS"], "swagger-results.json").write_text(json.dumps(report, indent=2) + "\n")
