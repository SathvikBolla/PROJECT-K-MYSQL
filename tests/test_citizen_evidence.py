from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.database.connection import transaction
from backend.main import create_app
from backend.routing.evidence import evaluate, match, summary
from backend.routing.geo import project

# On the equator a degree has this many metres under the specified mean Earth radius.
METRES_PER_DEGREE = 111195.0802335329


def item(key, x, y, severity="S1"):
    return dict(id=key, longitude=x / METRES_PER_DEGREE, latitude=y / METRES_PER_DEGREE, severity=severity)


@pytest.mark.parametrize("metres,qualifies", [(49, True), (50, True), (51, False)])
def test_exact_geographical_boundary(metres, qualifies):
    line = [(0, 0), (.01, 0)]
    row = item(9, 300, metres)
    assert bool(match(line, [row])) is qualifies
    assert project((row["longitude"], row["latitude"]), *line) == pytest.approx((metres, 300), abs=.000001)


def test_endpoints_curve_and_shared_corridors():
    p = [(0, 0), (.004, 0), (.004, .004)]
    observations = [item(1, -49, 0), item(2, -51, 0), item(3, 444.78032, 220, "Unknown"), item(3, 444.78032, 220, "Unknown")]
    found = match(p, observations)
    assert [x["id"] for x in found] == [1, 3]
    assert found[0]["along_m"] == 0
    assert found[1]["along_m"] == pytest.approx(664.78, abs=.02)
    assert [item["id"] for item in match(p[1:], observations)] == [3]
    assert summary("matched", found, 889)["counts"] == {"S1": 1, "S2": 0, "S3": 0, "Unknown": 1}
    assert summary("zero", [], 10)["percentages"]["Unknown"] == 0
    assert summary("partial", [], 10)["total"] is None
    assert summary("unavailable", [], 10)["total"] is None


def test_repeatable_read_cross_city_soft_deletion_and_revision(test_database):
    token = uuid4().hex
    with transaction(test_database) as db:
        db.execute("INSERT INTO states(code,name) VALUES ('XW','Fixture state')")
        db.execute("INSERT INTO cities(state_code,name) VALUES ('XW',%s)", (token,))
        city = db.lastrowid
        db.execute("INSERT INTO dataset_revisions(operation) VALUES ('historical_import')")
        rev = db.lastrowid
        statement = """INSERT INTO accidents(state_code,city_id,severity_code,original_severity,origin,source_id,
            source_name,revision_id,latitude,longitude,source_payload,deleted_at)
            VALUES ('XW',%s,'Unknown',1,'historical',%s,'fixture',%s,%s,0.003,'{}',%s)"""
        for offset, deleted in [(0.0001, None), (0.0002, "2026-01-01 00:00:00")]:
            db.execute(statement, (city, f"{token}-{offset}", rev, offset, deleted))
    try:
        revision, findings = evaluate(test_database, [[(0, 0), (.01, 0)], [(2, 2), (2.01, 2)]])
        assert revision == rev
        assert [status for status, _ in findings] == ["matched", "zero"]
        matches = findings[0][1]
        assert [(r["city"], r["severity"], r["original_severity"]) for r in matches] == [(token, "Unknown", 1)]
        app = create_app(test_database)
        route_id = "a" * 32
        app.state.citizen.save(route_id, revision, ("matched", matches))
        with TestClient(app) as client:
            path = f"/api/v1/routes/{route_id}/observations"
            assert client.get(path, params={"revision": rev, "limit": 1}).json()["total"] == 1
            with transaction(test_database) as db:
                db.execute("INSERT INTO dataset_revisions(operation) VALUES ('fixture_change')")
                update = db.lastrowid
            assert client.get(path, params={"revision": rev}).status_code == 409
    finally:
        with transaction(test_database) as db:
            db.execute("DELETE FROM accidents WHERE revision_id=%s", (rev,))
            db.execute("DELETE FROM dataset_revisions WHERE id IN %s", ((rev, locals().get("update", rev)),))
            db.execute("DELETE FROM cities WHERE id=%s", (city,))
            db.execute("DELETE FROM states WHERE code='XW'")


def test_body_limit_and_public_api_validation():
    with TestClient(create_app()) as client:
        path = "/api/v1/routes/compare"
        assert client.post(path, content=b" " * 3000).status_code == 413
        assert client.post(path, json={"city_id": -1}).status_code == 422
        assert client.get("/api/v1/catalog/cities?state=bad").status_code == 422
        assert client.get("/api/v1/routes/not-a-route/observations").status_code == 422
        assert client.get("/api/v1/map/roads?city_id=1&south=0&north=10&west=0&east=10").status_code == 422
