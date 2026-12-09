from dataclasses import replace
from pathlib import Path
import subprocess
from uuid import uuid4

from fastapi.testclient import TestClient
import pymysql
import pytest

from backend.config import ROOT, Settings
from backend.database.connection import transaction
from backend.main import create_app
from backend.services.revisions import ChangeActor, add_audit, add_revision
from scripts.import_history import INSERT_ACCIDENT, coordinates, normalized_severity
from scripts.migrate import migrate


def test_pages_openapi_and_health():
    with TestClient(create_app()) as client:
        for path, label in (("/", "Road safety, informed by history"), ("/citizen", "Citizen Portal"),
                            ("/government", "Historical Spatial Dashboard"), ("/css/site.css", "background"),
                            ("/js/dataset.js", "/government/dataset-revision"), ("/docs", "Swagger UI")):
            response = client.get(path)
            assert response.status_code == 200
            assert label in response.text
        schema = client.get("/api/v1/openapi.json").json()
        assert "/api/v1/government/dataset-revision" in schema["paths"]
        assert all("/auth/" not in path for path in schema["paths"])
        assert "/api/v1/routes" not in schema["paths"]
        assert client.get("/api/v1/health").json() == {"status": "ok"}
        assert client.get("/.env").status_code == 404
        assert client.get("/data/osm/Chicago.osm.pbf").status_code == 404


def test_readiness_tracks_mysql(test_database):
    with TestClient(create_app(test_database)) as client:
        assert client.get("/api/v1/ready").json() == {"status": "ready"}
    with TestClient(create_app(replace(test_database, port=1))) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json()["code"] == "database_unavailable"
        assert response.json()["requestId"] == response.headers["X-Request-ID"]
        assert test_database.password not in response.text


def test_migrations_rerun_and_tables(test_database):
    migrate(test_database)
    with transaction(test_database) as db:
        db.execute("SHOW TABLES")
        tables = {next(iter(row.values())) for row in db}
        assert {"states", "cities", "locations", "accidents", "severity_categories", "road_nodes", "road_edges",
                "road_restrictions", "government_users", "government_roles", "government_sessions", "audit_logs",
                "dataset_revisions", "ml_model_versions", "ml_fitted_history"} <= tables
        db.execute("SHOW INDEX FROM accidents")
        assert {"uq_accident_source", "ix_accidents_geo", "ix_accidents_scope"} <= {r["Key_name"] for r in db}
        db.execute("SELECT code FROM severity_categories ORDER BY display_order")
        assert [row["code"] for row in db] == ["S1", "S2", "S3", "Unknown"]


@pytest.mark.parametrize("raw,expected", [(1, "Unknown"), (None, "Unknown"), (99, "Unknown"),
                                           (2, "S1"), (3, "S2"), (4, "S3")])
def test_severity(raw, expected):
    assert normalized_severity(raw) == expected


@pytest.mark.parametrize("pair", [("nan", "1"), ("90.1", "0"), ("1", "-180.1")])
def test_invalid_coordinate(pair):
    with pytest.raises(ValueError):
        coordinates(*pair)


def test_accident_constraints_and_atomic_audit(test_database):
    marker = uuid4().hex
    statement = """INSERT INTO accidents
        (state_code, city_id, origin, source_id, source_name, source_payload, original_severity,
         severity_code, latitude, longitude, revision_id)
        VALUES (%s,%s,'historical',%s,'isolated-fixture','{}',1,%s,%s,10,%s)"""
    with pytest.raises(RuntimeError, match="rollback fixture"):
        with transaction(test_database) as db:
            db.execute("INSERT INTO states (code,name) VALUES ('AA','test A'),('BB','test B')")
            db.execute("INSERT INTO cities (state_code,name) VALUES ('AA',%s)", (marker,))
            city = db.lastrowid
            rev = add_revision(db, "fixture", source_name="isolated-fixture", version=marker)
            batch = [
                ("AA", city, "Unknown", 1, "historical", marker + suffix, "isolated-fixture", rev,
                 30, 10, None, None, None, None, None, None, None, None, None, None, "{}")
                for suffix in ("", "-second")
            ]
            assert db.executemany(INSERT_ACCIDENT, batch) == 2
            db.execute("SELECT original_severity, severity_code, version FROM accidents WHERE source_id=%s", (marker,))
            assert db.fetchone() == {"original_severity": 1, "severity_code": "Unknown", "version": 1}
            for params in (("AA", city, marker, "Unknown", 30, rev),
                           ("BB", city, marker + "bad-city", "Unknown", 30, rev),
                           ("AA", city, marker + "bad-severity", "S4", 30, rev)):
                with pytest.raises(pymysql.IntegrityError):
                    db.execute(statement, params)
            with pytest.raises(pymysql.MySQLError) as invalid:
                db.execute(statement, ("AA", city, marker + "bad-latitude", "Unknown", 91, rev))
            assert invalid.value.args[0] == 3819
            db.execute("""UPDATE accidents SET deleted_at=UTC_TIMESTAMP(6), version=version+1
                          WHERE source_id=%s AND version=%s AND deleted_at IS NULL""", (marker, 1))
            assert db.rowcount == 1
            db.execute("UPDATE accidents SET version=version+1 WHERE source_id=%s AND version=%s", (marker, 1))
            assert db.rowcount == 0
            add_audit(db, "fixture", "accidents", entity_id=marker, revision_id=rev,
                      actor=ChangeActor.ANONYMOUS_LOCAL_DEMO, details={"actor_kind": "ignored"})
            db.execute("""SELECT a.actor_id, r.actor_id AS revision_actor,
                          JSON_UNQUOTE(JSON_EXTRACT(a.details, '$.actor_kind')) AS actor_kind
                          FROM audit_logs a JOIN dataset_revisions r ON r.id=a.revision_id
                          WHERE a.entity_id=%s""", (marker,))
            assert db.fetchone() == {"actor_id": None, "revision_actor": None, "actor_kind": "anonymous_local_demo"}
            raise RuntimeError("rollback fixture")
    with transaction(test_database) as db:
        for table, key in (("accidents", "source_id"), ("dataset_revisions", "source_version"),
                           ("audit_logs", "entity_id"), ("cities", "name")):
            db.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE {key}=%s", (marker,))
            assert db.fetchone()["n"] == 0


def test_public_runtime_has_select_only_grants():
    settings = Settings.from_env()
    assert settings.database == "project_k_mysql"
    assert settings.username == "project_k_app"
    with transaction(settings) as db:
        db.execute("SHOW GRANTS")
        grants = [next(iter(row.values())) for row in db]
    audit = [grant for grant in grants if "audit_logs" in grant]
    assert len(audit) == 1 and audit[0].startswith("GRANT SELECT ")
    assert not any(word in grant for word in ("INSERT", "UPDATE", "DELETE", "ALL PRIVILEGES", "government_sessions")
                   for grant in grants)
    assert not any("project_k_mysql`.*" in grant for grant in grants)


def test_stack_compliance_and_origin():
    requirements = (ROOT / "requirements.txt").read_text().lower()
    assert all(name in requirements for name in ("fastapi", "pymysql", "uvicorn", "python-dotenv"))
    assert not any(name in requirements for name in ("flask", "django", "duckdb", "psycopg", "sqlite", "pymongo", "osmium", "argon2"))
    assert not list((ROOT / "frontend").rglob("package.json"))
    assert not any("sqlite3" in path.read_text() for path in (ROOT / "backend").rglob("*.py"))
    remotes = subprocess.check_output(("git", "remote"), cwd=ROOT, text=True).split()
    assert remotes == ["origin"]
    for flag in ("--all", "--push"):
        urls = subprocess.check_output(("git", "remote", "get-url", flag, "origin"), cwd=ROOT, text=True).split()
        assert urls == ["https://github.com/SathvikBolla/PROJECT-K-MYSQL.git"]
    top = subprocess.check_output(("git", "rev-parse", "--show-toplevel"), cwd=ROOT, text=True).strip()
    assert Path(top).resolve() == ROOT
    assert subprocess.check_output(("git", "branch", "--show-current"), cwd=ROOT, text=True).strip() == "main"
