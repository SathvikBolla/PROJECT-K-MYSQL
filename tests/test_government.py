"""Effectful Phase 3 checks use the isolated genuine-data demo schema only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
from threading import Barrier
from time import perf_counter
from uuid import uuid4

from dotenv import dotenv_values
from fastapi.testclient import TestClient
import pymysql
import pytest

from backend.config import ROOT, Settings
from backend.database.connection import transaction, writer_settings
from backend.government.analytics import world
from backend.main import create_app
from backend.routing.evidence import match
from backend.security.write_policy import WritePolicy

BASE = "/api/v1"
GOV = BASE + "/government"
ORIGIN = "http://127.0.0.1:8019"
ACTOR = "anonymous_local_demo"


@pytest.fixture(scope="session")
def demo_settings():
    values = dotenv_values(ROOT / ".env.phase3-demo")
    if not values and not os.getenv("PK_PHASE3_REQUIRED"):
        pytest.skip("Provision the isolated demo with python -m scripts.setup_government_demo")
    assert values.get("PK_DB_NAME") == "project_k_mysql_demo"
    return replace(Settings.from_env(), database=values["PK_DB_NAME"], username=values["PK_DB_USER"],
                   password=values["PK_DB_PASSWORD"], writer_username=values["PK_WRITER_USER"],
                   writer_password=values["PK_WRITER_PASSWORD"], production=False,
                   write_policy=WritePolicy.configure("local-demo", ORIGIN, "", production=False))


@pytest.fixture
def fixtures(demo_settings):
    tokens = []

    def key():
        item = str(uuid4())
        tokens.append(item)
        return item

    yield key

    # Roll back only this test's fixture records, retaining the verified source copy.
    if not tokens:
        return
    settings = replace(demo_settings, username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    assert settings.database == "project_k_mysql_demo"
    revs = []
    with transaction(settings) as db:
        for token in tokens:
            for table, entity in (("locations", "location"), ("accidents", "accident")):
                db.execute(f"SELECT id FROM {table} WHERE request_key=%s", (token,))
                row = db.fetchone()
                if not row:
                    continue
                db.execute("SELECT revision_id FROM audit_logs WHERE entity=%s AND entity_id=%s",
                           (entity, str(row["id"])))
                revs.extend(entry["revision_id"] for entry in db.fetchall())
                db.execute("DELETE FROM audit_logs WHERE entity=%s AND entity_id=%s", (entity, str(row["id"])))
                if table == "locations":
                    db.execute("DELETE FROM routing_location_checks WHERE location_id=%s", (row["id"],))
                db.execute(f"DELETE FROM {table} WHERE id=%s", (row["id"],))
        db.executemany("DELETE FROM dataset_revisions WHERE id=%s", [(rev,) for rev in revs])


def ok(response, status=200):
    assert response.status_code == status, response.text[:800]
    return response.json()


def chicago(settings):
    with transaction(settings) as db:
        db.execute("SELECT id FROM cities WHERE state_code='IL' AND name='Chicago'")
        return db.fetchone()["id"]


def comparison(client, city_id):
    names = {p["name"]: p for p in ok(client.get(BASE + "/catalog/locations",
                                              params={"city_id": city_id}))["items"]}
    query = {"city_id": city_id, "origin_id": names["North/Clybourn"]["id"],
             "destination_id": names["Quincy"]["id"], "departure": "2026-12-09T12:00"}
    reply = ok(client.post(BASE + "/routes/compare", json=query))
    assert len(reply["routes"]) >= 2
    return reply, names


def coordinate_candidates(routes):
    points = [route["geometry"]["coordinates"] for route in routes]
    first = points[0][len(points[0]) // 2]
    # A midpoint on route 2 beyond 50 m from route 1 isolates alternate-corridor effects.
    second = next(p for p in points[1] if not matching(p, points[0]))
    return first, second


def matching(point, line):
    return bool(match(line, [{"id": 0, "latitude": point[1], "longitude": point[0]}]))


def test_spatial_severity_and_protected_writes(demo_settings):
    public = replace(demo_settings, write_policy=WritePolicy(), production=True)
    with TestClient(create_app(public), base_url=ORIGIN, client=("127.0.0.1", 1234)) as client:
        assert client.get("/government").is_success
        assert ok(client.get(GOV + "/write-capability")) == {"enabled": False, "mode": "disabled"}
        assert client.post(GOV + "/accidents", json={}, headers={"Origin": ORIGIN}).status_code == 403
    with TestClient(create_app(replace(public, production=False)), base_url=ORIGIN) as client:
        with transaction(demo_settings) as db:
            db.execute("SELECT id FROM cities WHERE state_code='FL' AND name='Miami'")
            city = db.fetchone()["id"]
            db.execute("""SELECT severity_code AS severity, COUNT(*) AS n FROM accidents
                          WHERE city_id=%s AND deleted_at IS NULL GROUP BY severity_code""", (city,))
            expected = {row["severity"]: row["n"] for row in db.fetchall()}
        nationwide = ok(client.get(GOV + "/severity", params={"origin": "historical"}))
        assert nationwide["total"] == 200000
        assert nationwide["unassigned"] == 7
        assert nationwide["counts"] == {"S1": 132253, "S2": 37480, "S3": 30267, "Unknown": 0}
        with transaction(demo_settings) as db:
            db.execute("SELECT state_code, COUNT(*) AS n FROM accidents WHERE city_id IS NULL GROUP BY state_code")
            unassigned = db.fetchall()
        for row in unassigned:
            result = ok(client.get(GOV + "/severity", params={"state": row["state_code"], "unassigned": True}))
            assert result["total"] == result["unassigned"] == row["n"]
        scope = {"state": "FL", "city_id": city}
        severity = ok(client.get(GOV + "/severity", params=scope))
        assert severity["total"] == sum(expected.values()) > 0
        assert {key: value for key, value in severity["counts"].items() if value} == expected
        spatial = ok(client.get(GOV + "/spatial", params=dict(scope, south=25, north=27, west=-81, east=-79, zoom=9)))
        assert spatial["status"] == "complete"
        assert spatial["visible_total"] == spatial["represented_total"] == severity["total"]
        assert all(row["density_per_km2"] > 0 and sum(row["counts"].values()) == row["total"] for row in spatial["cells"])
        assert all(25 <= row["latitude"] <= 27 and -81 <= row["longitude"] <= -79 for row in spatial["cells"])
        detail = ok(client.get(GOV + "/spatial", params=dict(scope, south=25.50, north=26, west=-80.52, east=-80.10, zoom=13)))
        assert detail["grid_level"] > spatial["grid_level"] and detail["visible_total"] == severity["total"]
        assert client.get(GOV + "/severity", params={"state": "IL", "city_id": city}).status_code == 422
        empty = ok(client.get(GOV + "/severity", params=dict(scope, start="1900-01-01", end="1900-01-01")))
        assert empty["status"] == "empty" and empty["bounds"] is None and not any(empty["percentages"].values())
        unknown = ok(client.get(GOV + "/severity", params=dict(scope, severity="Unknown")))
        assert unknown["counts"]["Unknown"] == 0 and unknown["total"] == 0
        assert ok(client.get(GOV + "/severity", params=dict(scope, severity="S3")))["total"] == expected["S3"]
        assert client.get(GOV + "/severity", params={"state": "FL", "start": "2025-01-01", "end": "2020-01-01"}).status_code == 422
        assert ok(client.get(GOV + "/accidents", params={"q": "' OR 1=1 --"}))["items"] == []
        rows = ok(client.get(GOV + "/accidents", params=dict(scope, limit=2)))
        next_rows = ok(client.get(GOV + "/accidents", params=dict(scope, limit=2, offset=rows["next_offset"])))
        assert len(rows["items"]) == len(next_rows["items"]) == 2
        assert rows["items"][-1]["id"] > next_rows["items"][0]["id"]
    with transaction(writer_settings(demo_settings)) as db:
        for statement in ("UPDATE audit_logs SET entity=entity WHERE id=0", "DELETE FROM accidents WHERE id=0"):
            with pytest.raises(pymysql.MySQLError) as error:
                db.execute(statement)
            assert error.value.args[0] in (1142, 1143)
    with transaction(demo_settings) as db, pytest.raises(pymysql.MySQLError) as error:
        db.execute("UPDATE accidents SET description=description WHERE id=0")
    assert error.value.args[0] in (1142, 1143)


def test_actual_revision_scenarios(demo_settings, fixtures, monkeypatch):
    city = chicago(demo_settings)
    scope = {"state": "IL", "city_id": city}
    view = dict(scope, south=41.60, north=42.10, west=-88, east=-87.50, zoom=9)
    timings, observations = {}, {}
    with TestClient(create_app(demo_settings), base_url=ORIGIN, client=("127.0.0.1", 1234),
                    headers={"Origin": ORIGIN}) as client:
        assert ok(client.get(GOV + "/write-capability"))["enabled"]
        started = perf_counter()
        baseline, names = comparison(client, city)
        timings["cold_citizen_compare_ms"] = round((perf_counter() - started) * 1000, 1)
        routes = baseline["routes"]
        first, second = coordinate_candidates(routes)
        current = baseline["dataset_revision"]

        def snapshot(label, reply=None):
            current_reply = reply or comparison(client, city)[0]
            start = perf_counter()
            severity = ok(client.get(GOV + "/severity", params=scope))
            timings[f"{label}_severity_ms"] = round((perf_counter() - start) * 1000, 1)
            start = perf_counter()
            spatial = ok(client.get(GOV + "/spatial", params=view))
            timings[f"{label}_spatial_ms"] = round((perf_counter() - start) * 1000, 1)
            assert spatial["revision"] == current_reply["dataset_revision"] == severity["revision"]
            assert spatial["status"] == "complete"
            with transaction(demo_settings) as independent:
                independent.execute("""SELECT severity_code, COUNT(*) AS n FROM accidents
                    WHERE city_id=%s AND deleted_at IS NULL GROUP BY severity_code""", (city,))
                expected = {r["severity_code"]: r["n"] for r in independent.fetchall()}
                independent.execute("""SELECT COUNT(*) AS n FROM accidents WHERE city_id=%s AND deleted_at IS NULL
                    AND latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s""",
                                    (city, view["south"], view["north"], view["west"], view["east"]))
                assert independent.fetchone()["n"] == spatial["visible_total"]
            assert {code: n for code, n in severity["counts"].items() if n} == expected
            result = {"revision": severity["revision"], "government_total": severity["total"],
                      "government_counts": severity["counts"], "heatmap_total": spatial["visible_total"],
                      "routes": [{"total": route["historical"]["total"], "counts": route["historical"]["counts"]}
                                 for route in current_reply["routes"]]}
            observations[label] = result
            return result, current_reply, spatial

        before, _, base_map = snapshot("baseline", baseline)
        payload = dict(scope, latitude=first[1], longitude=first[0], severity="S3",
                       description="Phase 3 isolated verification <script>test</script>", request_key=fixtures())

        def write(label, method, path, body, expected=200):
            nonlocal current
            start = perf_counter()
            result = ok(client.request(method, GOV + path, json=body), expected)
            timings[label + "_write_ms"] = round((perf_counter() - start) * 1000, 1)
            revision = result["revision"]
            assert revision > current
            assert client.get(BASE + f"/routes/{routes[0]['id']}/observations",
                              params={"revision": current}).status_code == 409
            assert client.get(GOV + "/spatial", params=dict(view, revision=current)).status_code == 409
            current = revision
            return result["item"]

        def verify_routes(reply, key, point, severity=None):
            baseline_counts = {r["id"]: r["historical"]["counts"] for r in routes}
            for route in reply["routes"]:
                items = ok(client.get(BASE + f"/routes/{route['id']}/observations",
                                      params={"revision": current}))["items"]
                expected = point is not None and matching(point, route["geometry"]["coordinates"])
                found = [item for item in items if item["id"] == key]
                assert bool(found) == expected
                delta = {**baseline_counts[route["id"]]}
                if expected:
                    assert found[0]["severity"] == severity and found[0]["origin"] == "government"
                    delta[severity] += 1
                    assert sum(a["counts"][severity] for a in route["historical"]["advisories"]) == delta[severity]
                assert route["historical"]["counts"] == delta

        bad = client.post(GOV + "/accidents", json=dict(payload, state="CO"))
        assert bad.status_code == 422
        assert client.post(GOV + "/accidents", json=dict(payload, latitude=91)).status_code == 422
        assert client.post(GOV + "/accidents", json=dict(payload, severity="Unknown")).status_code == 422
        assert client.post(GOV + "/accidents", json=dict(payload, description="   ")).status_code == 422
        assert client.post(GOV + "/accidents", json=dict(payload, description="x" * 17000)).status_code == 413
        a = write("A_create", "POST", "/accidents", payload, 201)
        path = f"/accidents/{a['id']}"
        assert a["change_actor"] == ACTOR and a["version"] == 1
        assert ok(client.get(GOV + path)) == a
        assert ok(client.post(GOV + "/accidents", json=payload), 201)["replayed"]
        assert client.post(GOV + "/accidents", json=dict(payload, severity="S2")).status_code == 409
        after_create, compare_a, map_a = snapshot("A_create")
        assert after_create["government_total"] == before["government_total"] + 1
        assert after_create["government_counts"]["S3"] == before["government_counts"]["S3"] + 1
        assert map_a["visible_total"] == base_map["visible_total"] + 1
        verify_routes(compare_a, a["id"], first, "S3")
        with monkeypatch.context() as failing:
            def audit_failure(*args, **kwargs):
                raise pymysql.OperationalError(1644, "isolated rollback fixture")
            failing.setattr("backend.government.management.add_audit", audit_failure)
            assert client.patch(GOV + path, json={"expected_version": 1, "severity": "S2"}).status_code == 503
        assert ok(client.get(GOV + path)) == a
        assert ok(client.get(GOV + "/dataset-revision"))["revision"] == current
        b = write("B_severity", "PATCH", path, {"expected_version": 1, "severity": "S2"})
        assert b["version"] == 2 and client.patch(GOV + path, json={"expected_version": 1, "severity": "S3"}).status_code == 409
        after_severity, compare_b, map_b = snapshot("B_severity")
        assert after_severity["government_total"] == after_create["government_total"]
        assert after_severity["government_counts"]["S2"] == before["government_counts"]["S2"] + 1
        assert after_severity["government_counts"]["S3"] == before["government_counts"]["S3"]
        assert map_a["cells"] != map_b["cells"] and map_a["visible_total"] == map_b["visible_total"]
        verify_routes(compare_b, a["id"], first, "S2")
        full = {k: payload[k] for k in ("state", "city_id", "description")}
        c = write("C_coordinates", "PUT", path, dict(full, expected_version=2, severity="S2",
                                                    longitude=second[0], latitude=second[1]))
        assert c["version"] == 3
        assert (c["longitude"], c["latitude"]) == pytest.approx(second, abs=1e-6)
        after_move, compare_c, map_c = snapshot("C_coordinates")
        assert after_move["government_counts"] == after_severity["government_counts"]
        assert map_c["cells"] != map_b["cells"]
        x, y = world(*second)
        level = map_c["grid_level"]
        cell_id = f"{level}/{int(x * 2**level)}/{int(y * 2**level)}"
        original_cells = {cell["id"]: cell for cell in base_map["cells"]}
        updated_cell = next(cell for cell in map_c["cells"] if cell["id"] == cell_id)
        original_s2 = original_cells.get(cell_id, {}).get("counts", {}).get("S2", 0)
        assert updated_cell["counts"]["S2"] == original_s2 + 1
        verify_routes(compare_c, a["id"], second, "S2")
        assert after_move["routes"][0] == before["routes"][0]
        assert after_move["routes"][1]["total"] == before["routes"][1]["total"] + 1
        d = write("D_soft_delete", "DELETE", path, {"expected_version": 3})
        assert d["deleted_at"] and d["version"] == 4 and client.get(GOV + path).status_code == 404
        after_delete, compare_d, map_d = snapshot("D_soft_delete")
        assert after_delete["government_counts"] == before["government_counts"]
        assert map_d["cells"] == base_map["cells"]
        verify_routes(compare_d, a["id"], None)

        anchor = names["North/Clybourn"]
        geo = ok(client.get(GOV + f"/locations/{anchor['id']}"))
        loc = write("E_location_create", "POST", "/locations",
                    dict(scope, request_key=fixtures(), name="Phase 3 verified demo location",
                         latitude=geo["road_latitude"], longitude=geo["road_longitude"]), 201)
        assert loc["routing"] == "validated" and loc["snap_distance_m"] <= 100
        location_path = f"/locations/{loc['id']}"

        def catalogue():
            return {p["id"]: p for p in ok(client.get(BASE + "/catalog/locations", params={"city_id": city}))["items"]}

        eligible = catalogue()
        assert loc["id"] in eligible
        observations["E_location_create"] = {"revision": current, "eligible_count": len(eligible),
                                             "location_id": loc["id"], "snap_m": loc["snap_distance_m"]}
        renamed = write("E_location_rename", "PATCH", location_path, {"expected_version": 1, "name": "Phase 3 renamed location"})
        assert catalogue()[loc["id"]]["name"] == renamed["name"]
        observations["E_location_rename"] = {"revision": current, "eligible_count": len(catalogue())}
        final = write("E_location_deactivate", "DELETE", location_path, {"expected_version": 2})
        assert final["routing"] == "deactivated" and final["deactivated_at"]
        assert loc["id"] not in catalogue()
        observations["E_location_deactivate"] = {"revision": current, "eligible_count": len(catalogue())}
        with transaction(demo_settings) as db:
            db.execute("SELECT id FROM cities WHERE state_code='FL' AND name='Miami'")
            miami = db.fetchone()["id"]
        unproven = ok(client.post(GOV + "/locations", json={"state": "FL", "city_id": miami,
                    "latitude": 25.76, "longitude": -80.20, "name": "Isolated nonpilot location",
                    "request_key": fixtures()}), 201)["item"]
        assert unproven["routing"] == "unsupported" and unproven["active"] and unproven["road_node"] is None
        assert ok(client.get(BASE + "/catalog/locations", params={"city_id": miami}))["items"] == []
        with transaction(demo_settings) as db:
            db.execute("SELECT version, deleted_at FROM accidents WHERE id=%s", (a["id"],))
            stored = db.fetchone()
            assert stored["version"] == 4 and stored["deleted_at"]
            db.execute("SELECT action, actor_id, details FROM audit_logs WHERE entity='accident' AND entity_id=%s ORDER BY id",
                       (str(a["id"]),))
            events = db.fetchall()
            assert [row["action"] for row in events] == ["create", "update", "update", "delete"]
            assert all(row["actor_id"] is None and json.loads(row["details"])["actor_kind"] == ACTOR for row in events)
            assert json.loads(events[-1]["details"])["updated"]["deleted_at"]
        if os.getenv("PK_PHASE3_EVIDENCE"):
            Path(os.environ["PK_PHASE3_EVIDENCE"]).write_text(json.dumps(
                {"scope": "Isolated demo copy, Chicago", "scenarios": observations, "timings_ms": timings},
                indent=2) + "\n")


def test_effectful_write_boundaries_and_application_restart(demo_settings, fixtures):
    city = chicago(demo_settings)
    local = demo_settings.write_policy
    trusted = "https://project-k.internal"
    private = WritePolicy.configure("private-network", trusted, "10.42.0.0/24", production=True)
    payload = {"state": "IL", "city_id": city, "latitude": 41.88, "longitude": -87.63,
               "severity": "S1", "description": "Isolated write policy test", "request_key": fixtures()}
    denied = [
        (local, ORIGIN, "127.0.0.1", {}),
        (local, ORIGIN, "127.0.0.1", {"Origin": "https://wrong.example"}),
        (local, ORIGIN, "127.0.0.1", {"Origin": ORIGIN, "X-Forwarded-For": "127.0.0.1"}),
        (local, ORIGIN, "203.0.113.2", {"Origin": ORIGIN}),
        (private, trusted, "10.42.1.9", {"Origin": trusted}),
    ]
    for policy, root, peer, headers in denied:
        with TestClient(create_app(replace(demo_settings, write_policy=policy)),
                        base_url=root, client=(peer, 1234)) as client:
            assert client.post(GOV + "/accidents", json=payload, headers=headers).status_code == 403
            assert client.post(GOV + "/locations", json={}, headers=headers).status_code == 403
    # Use an actual MySQL write behind the trusted-peer policy. This is a local transport
    # emulation and does not stand in for verifying a deployed private ingress.
    with TestClient(create_app(replace(demo_settings, write_policy=private)),
                    base_url=trusted, client=("10.42.0.7", 1234)) as client:
        item = ok(client.post(GOV + "/accidents", json=payload, headers={"Origin": trusted}), 201)["item"]
        assert item["change_actor"] == "anonymous_private_network"
    with TestClient(create_app(demo_settings), base_url=ORIGIN, client=("127.0.0.1", 1234),
                    headers={"Origin": ORIGIN}) as restarted:
        path = GOV + f"/accidents/{item['id']}"
        assert ok(restarted.get(path)) == item
        contest = Barrier(2)

        def edit(severity):
            contest.wait(timeout=5)
            return restarted.patch(path, json={"expected_version": 1, "severity": severity})

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(edit, ("S2", "S3")))
        assert sorted(response.status_code for response in outcomes) == [200, 409]
        assert ok(restarted.get(path))["version"] == 2


def test_imported_provenance_survives_edit(demo_settings):
    root = replace(demo_settings, username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    assert root.database == "project_k_mysql_demo"
    with transaction(demo_settings) as db:
        db.execute("""SELECT * FROM accidents WHERE origin='historical' AND change_actor IS NULL AND state_code='IL'
                      AND city_id IS NOT NULL AND deleted_at IS NULL ORDER BY id LIMIT 1""")
        saved = db.fetchone()
    key = saved["id"]
    revision = None
    try:
        with TestClient(create_app(demo_settings), base_url=ORIGIN, client=("127.0.0.1", 1234),
                        headers={"Origin": ORIGIN}) as client:
            changed = ok(client.patch(GOV + f"/accidents/{key}", json={
                "expected_version": saved["version"], "description": "Isolated provenance check"}))
            revision = changed["revision"]
            assert changed["item"]["origin"] == "historical" and changed["item"]["change_actor"] == ACTOR
        with transaction(demo_settings) as db:
            db.execute("SELECT * FROM accidents WHERE id=%s", (key,))
            edited = db.fetchone()
        permitted = {"description", "updated_at", "version", "change_actor", "revision_id"}
        assert {k: v for k, v in edited.items() if k not in permitted} == {
            k: v for k, v in saved.items() if k not in permitted}
    finally:
        if revision:
            with transaction(root) as db:
                db.execute("""UPDATE accidents SET description=%s,updated_at=%s,version=%s,change_actor=%s,revision_id=%s
                    WHERE id=%s AND revision_id=%s""",
                           (*(saved[field] for field in ("description", "updated_at", "version", "change_actor", "revision_id")),
                            key, revision))
                db.execute("DELETE FROM audit_logs WHERE entity='accident' AND entity_id=%s AND revision_id=%s",
                           (str(key), revision))
                db.execute("DELETE FROM dataset_revisions WHERE id=%s", (revision,))
