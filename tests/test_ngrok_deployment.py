"""Public tunnel profile keeps local administration and secrets private."""
from dataclasses import replace

from fastapi.testclient import TestClient
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.security.write_policy import WritePolicy
from scripts.serve_local import require_limited_writer, require_read_only
from scripts.serve_ngrok import PRIVATE_PATHS, WRITES


def test_public_tunnel_scope_and_compression():
    public = replace(Settings.from_env(), write_policy=WritePolicy(), ml_enabled=False,
                     writer_username="", writer_password="")
    with TestClient(create_app(public, public_tunnel=True)) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok"}
        assert client.get("/api/v1/government/write-capability").json() == {"enabled": False, "mode": "disabled"}
        assert all(client.get(path).status_code == 404 for path in PRIVATE_PATHS)
        for path, code in WRITES:
            response = client.post(path, json={}, headers={"Origin": "http://127.0.0.1:8019",
                                                           "X-Forwarded-For": "127.0.0.1"})
            assert response.status_code == 403 and response.json()["code"] == code
        headers = client.get("/js/citizen.js", headers={"Accept-Encoding": "gzip"}).headers
        assert headers["content-encoding"] == "gzip"
        assert headers["strict-transport-security"] == "max-age=31536000"
        basemap = client.get("/assets/government-basemap.json")
        assert basemap.headers["content-encoding"] == "gzip"
        assert basemap.json()["layers"] and basemap.json()["source"]
    with pytest.raises(ValueError, match="read-only public tunnel"):
        create_app(replace(public, ml_enabled=True), public_tunnel=True)


def test_public_grants_reject_write_permissions_and_roles():
    class Grants:
        role = "NONE"
        grant = "GRANT SELECT ON `project_k_mysql`.`accidents` TO 'project_k_app'@'%'"

        def execute(self, _):
            pass

        def fetchone(self):
            return {"active_roles": self.role}

        def fetchall(self):
            return [{"grant": self.grant}]

    db = Grants()
    require_read_only(db, "project_k_mysql")
    for grant in (
        "GRANT SELECT, UPDATE ON `project_k_mysql`.`accidents` TO 'project_k_app'@'%'",
        "GRANT SELECT ON `project_k_mysql`.`accidents` TO 'project_k_app'@'%' WITH GRANT OPTION",
        "GRANT SELECT ON *.* TO 'project_k_app'@'%'",
    ):
        db.grant = grant
        with pytest.raises(SystemExit, match="table-scoped SELECT"):
            require_read_only(db, "project_k_mysql")
    db.role = "`unexpected_role`@`%`"
    with pytest.raises(SystemExit, match="roles"):
        require_read_only(db, "project_k_mysql")


def test_editor_writer_grants_are_limited_to_the_demo_schema():
    class Grants:
        def __init__(self, grants):
            self.grants = grants

        def execute(self, _):
            pass

        def fetchone(self):
            return {"active_roles": "NONE"}

        def fetchall(self):
            return [{"grant": item} for item in self.grants]

    allowed = ["GRANT USAGE ON *.* TO 'writer'@'%'",
               "GRANT SELECT, INSERT, UPDATE (`description`) ON `project_k_mysql_demo`.`accidents` TO 'writer'@'%'",
               "GRANT INSERT ON `project_k_mysql_demo`.`audit_logs` TO 'writer'@'%'"]
    require_limited_writer(Grants(allowed), "project_k_mysql_demo")
    for forbidden in ("GRANT DELETE ON `project_k_mysql_demo`.`accidents` TO 'writer'@'%'",
                      "GRANT SELECT ON `project_k_mysql`.`accidents` TO 'writer'@'%'",
                      "GRANT SELECT ON *.* TO 'writer'@'%'"):
        with pytest.raises(SystemExit, match="outside|unsupported"):
            require_limited_writer(Grants([*allowed, forbidden]), "project_k_mysql_demo")
