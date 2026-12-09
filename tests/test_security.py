from dataclasses import replace

from fastapi import Request
from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.security.write_policy import WritePolicy

BASE = "/api/v1/government"
LOCAL = "http://127.0.0.1:8018"
PRIVATE = "https://project-k.internal"


def test_read_only_endpoints_are_login_free(test_database):
    with TestClient(create_app(test_database)) as client:
        for route, key in (("/dataset-revision", "revision"), ("/audit-status", "latest_entry")):
            response = client.get(BASE + route)
            assert response.status_code == 200
            assert set(response.json()) == {key}
            assert "www-authenticate" not in response.headers
            assert "set-cookie" not in response.headers
            assert response.headers["Cache-Control"] == "no-store"
        assert client.get(BASE + "/auth/session").status_code == 404
        assert not client.get("/api/v1/openapi.json").json().get("components", {}).get("securitySchemes")


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_public_production_denies_dataset_writes(test_database, method):
    settings = replace(test_database, production=True, write_policy=WritePolicy())
    with TestClient(create_app(settings), client=("127.0.0.1", 12345)) as client:
        assert client.get("/citizen").status_code == client.get("/government").status_code == 200
        for target in ("/accidents", "/locations"):
            response = client.request(method, BASE + target, headers={"Origin": LOCAL})
            assert response.status_code == 403
            assert response.json()["code"] == "dataset_writes_disabled"
            assert response.json()["requestId"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("peer,headers,expected", [
    ("127.0.0.1", {"Origin": LOCAL}, 200),
    ("::1", {"Origin": LOCAL}, 200),
    ("127.0.0.1", {}, 403),
    ("127.0.0.1", {"Origin": "https://unrelated.example"}, 403),
    ("203.0.113.6", {"Origin": LOCAL}, 403),
    ("127.0.0.1", {"Origin": LOCAL, "X-Forwarded-For": "127.0.0.1"}, 403),
])
def test_local_demo_gate(test_database, peer, headers, expected):
    policy = WritePolicy.configure("local-demo", LOCAL, "", production=False)
    check_write_boundary(test_database, policy, peer, headers, expected, "anonymous_local_demo")


@pytest.mark.parametrize("peer,headers,expected", [
    ("10.42.0.7", {"Origin": PRIVATE}, 200),
    ("10.42.1.7", {"Origin": PRIVATE}, 403),
    ("203.0.113.6", {"Origin": PRIVATE, "X-Forwarded-For": "10.42.0.7"}, 403),
    ("10.42.0.7", {"Origin": "null"}, 403),
])
def test_private_network_gate(test_database, peer, headers, expected):
    policy = WritePolicy.configure("private-network", PRIVATE, "10.42.0.0/24", production=True)
    check_write_boundary(test_database, policy, peer, headers, expected, "anonymous_private_network")


def check_write_boundary(settings, policy, peer, headers, expected, actor):
    app = create_app(replace(settings, write_policy=policy))

    @app.post(BASE + "/test-only")
    def test_handler(request: Request):
        return {"actor": request.state.write_actor.value}

    with TestClient(app, client=(peer, 12345)) as client:
        response = client.post(BASE + "/test-only", headers=headers)
        assert response.status_code == expected
        if expected == 200:
            assert response.json() == {"actor": actor}
            assert client.post(BASE + "/accidents", headers=headers).status_code == 422
            assert client.post(BASE + "/locations", headers=headers).status_code == 422


@pytest.mark.parametrize("mode,origin,networks,production", [
    ("local-demo", LOCAL, "", True),
    ("local-demo", PRIVATE, "", False),
    ("private-network", PRIVATE, "", True),
    ("private-network", PRIVATE, "0.0.0.0/0", True),
    ("private-network", "http://project-k.internal", "10.42.0.0/24", True),
    ("private-network", PRIVATE + "/path", "10.42.0.0/24", True),
])
def test_unsafe_write_configuration_is_rejected(mode, origin, networks, production):
    with pytest.raises(ValueError):
        WritePolicy.configure(mode, origin, networks, production=production)
