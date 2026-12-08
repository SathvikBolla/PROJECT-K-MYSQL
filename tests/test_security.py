import secrets

from fastapi.testclient import TestClient
import pytest

from backend.database.connection import transaction
from backend.main import create_app
from backend.security.auth import PASSWORDS
from scripts.create_admin import create_admin

BASE = "/api/v1/government"


@pytest.fixture(scope="module")
def accounts(test_database):
    password = secrets.token_urlsafe(24)
    users = {role: "qa-" + secrets.token_hex(7) for role in ("viewer", "editor", "administrator")}
    create_admin(test_database, users["administrator"], password)
    with transaction(test_database) as db:
        db.executemany("INSERT INTO government_users (username, password_hash, role_code) VALUES (%s,%s,%s)",
                       [(users[role], PASSWORDS.hash(password), role) for role in ("viewer", "editor")])
    yield users, password
    with transaction(test_database) as db:
        for user in users.values():
            db.execute("SELECT id FROM government_users WHERE username=%s", (user,))
            actor = db.fetchone()["id"]
            db.execute("DELETE FROM government_sessions WHERE user_id=%s", (actor,))
            db.execute("DELETE FROM audit_logs WHERE actor_id=%s", (actor,))
            db.execute("DELETE FROM government_users WHERE id=%s", (actor,))


def signin(client, user, password):
    return client.post(BASE + "/auth/login", json={"username": user, "password": password})


def headers(response):
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "set-cookie" not in response.headers
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.mark.parametrize("role,can_admin,can_edit", [
    ("viewer", False, False), ("editor", False, True), ("administrator", True, True)])
def test_roles_and_logout(test_database, accounts, role, can_admin, can_edit):
    users, password = accounts
    with TestClient(create_app(test_database)) as client:
        denied = client.get(BASE + "/dataset-revision")
        assert denied.status_code == 401
        auth = headers(signin(client, users[role], password))
        verified = client.get(BASE + "/auth/session", headers=auth)
        assert verified.json()["role"] == role
        assert ("accidents:write" in verified.json()["permissions"]) is can_edit
        assert ("government:admin" in verified.json()["permissions"]) is can_admin
        assert client.get(BASE + "/dataset-revision", headers=auth).status_code == 200
        status = client.get(BASE + "/audit-status", headers=auth).status_code
        assert status == (200 if can_admin else 403)
        assert client.post(BASE + "/auth/logout", headers=auth).status_code == 204
        assert client.get(BASE + "/auth/session", headers=auth).status_code == 401


def test_secret_errors_and_expiry(test_database, accounts):
    users, password = accounts
    with TestClient(create_app(test_database)) as client:
        invalid = signin(client, users["viewer"], "wrong-password")
        nonexistent = signin(client, "no-such-user", "wrong-password")
        assert invalid.status_code == nonexistent.status_code == 401
        assert invalid.json()["message"] == nonexistent.json()["message"]
        assert "wrong-password" not in invalid.text
        too_long = signin(client, users["viewer"], "private" * 40)
        assert too_long.status_code == 422 and "private" not in too_long.text
        auth = headers(signin(client, users["viewer"], password))
        with transaction(test_database) as db:
            db.execute("""UPDATE government_sessions SET expires_at=UTC_TIMESTAMP(6)
                          WHERE user_id=(SELECT id FROM government_users WHERE username=%s)""", (users["viewer"],))
        assert client.get(BASE + "/auth/session", headers=auth).status_code == 401
        assert client.get(BASE + "/auth/session", headers={"Authorization": "Bearer fake"}).status_code == 401
