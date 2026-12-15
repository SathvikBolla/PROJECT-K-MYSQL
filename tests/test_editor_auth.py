"""Editor sessions protect public mutations without changing portal reads."""
from dataclasses import replace
from secrets import token_bytes
from time import time

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.security.editor_auth import COOKIE, password_digest
from backend.security.write_policy import WritePolicy

ORIGIN = "https://editor-example.ngrok-free.dev"
PASSWORD = "example-test-password"


def client():
    base = Settings.from_env()
    settings = replace(base, database="project_k_mysql_demo", username="reader", password="reader-secret",
                       writer_username="writer", writer_password="writer-secret", ml_enabled=True,
                       ml_artifacts="/fixture/artifacts", editor_password_hash=password_digest(PASSWORD, token_bytes(16)),
                       write_policy=WritePolicy.configure("editor-session", ORIGIN, "", production=False))
    return TestClient(create_app(settings, public_tunnel=True), base_url=ORIGIN)


def test_public_reads_and_authenticated_write_boundary():
    with client() as browser:
        assert browser.get("/government").status_code == 200
        assert browser.get("/api/v1/editor/session").json() == {
            "available": True, "authenticated": False, "csrf_token": None, "expires_at": None}
        assert browser.post("/api/v1/government/accidents", json={}).status_code == 403
        assert browser.post("/api/v1/ml/predict", json={}).status_code == 403
        wrong_origin = browser.post("/api/v1/editor/login", json={"password": PASSWORD},
                                    headers={"Origin": "https://unrelated.example"})
        assert wrong_origin.status_code == 403
        login = browser.post("/api/v1/editor/login", json={"password": PASSWORD}, headers={"Origin": ORIGIN})
        assert login.status_code == 200
        cookie = login.headers["set-cookie"]
        assert COOKIE in cookie and "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
        csrf = login.json()["csrf_token"]
        assert csrf and browser.get("/api/v1/editor/session").json()["authenticated"]
        assert browser.get("/api/v1/government/write-capability").json() == {
            "enabled": True, "mode": "editor-session"}
        assert browser.post("/api/v1/government/accidents", json={}, headers={"Origin": ORIGIN}).status_code == 403
        assert browser.post("/api/v1/government/accidents", json={},
                            headers={"Origin": ORIGIN, "X-CSRF-Token": "wrong"}).status_code == 403
        assert browser.post("/api/v1/government/accidents", json={},
                            headers={"Origin": "https://unrelated.example", "X-CSRF-Token": csrf}).status_code == 403
        assert browser.post("/api/v1/government/accidents", json={},
                            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}).status_code == 422
        assert browser.post("/api/v1/ml/predict", json={},
                            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}).status_code == 422
        logout = browser.post("/api/v1/editor/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
        assert logout.status_code == 200
        assert browser.get("/api/v1/government/write-capability").json()["enabled"] is False
        assert browser.post("/api/v1/government/accidents", json={}).status_code == 403


def test_bounded_attempts_and_expiry():
    with client() as browser:
        for _ in range(8):
            assert browser.post("/api/v1/editor/login", json={"password": "incorrect"},
                                headers={"Origin": ORIGIN}).status_code == 401
        assert browser.post("/api/v1/editor/login", json={"password": PASSWORD},
                            headers={"Origin": ORIGIN}).status_code == 429
    with client() as browser:
        login = browser.post("/api/v1/editor/login", json={"password": PASSWORD}, headers={"Origin": ORIGIN})
        assert login.status_code == 200
        for session in browser.app.state.editor_auth.sessions.values():
            session.expires = time() - 1
        assert browser.get("/api/v1/editor/session").json()["authenticated"] is False
        assert browser.post("/api/v1/government/accidents", json={},
                            headers={"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}).status_code == 403


def test_non_editor_profile_hides_session_without_breaking_public_reads():
    settings = replace(Settings.from_env(), write_policy=WritePolicy())
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8018") as browser:
        assert browser.get("/government").status_code == 200
        assert browser.get("/api/v1/editor/session").json() == {
            "available": False, "authenticated": False, "csrf_token": None, "expires_at": None}
        assert browser.post("/api/v1/editor/login", json={"password": PASSWORD}).status_code == 404
