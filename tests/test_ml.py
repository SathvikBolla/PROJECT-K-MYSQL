"""Phase 4 runs real inference only against the verified demo lookup and artifacts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
from threading import Event

from fastapi.testclient import TestClient
import pymysql
import pytest

from backend.config import ROOT
from backend.database.connection import transaction, writer_settings
from backend.main import create_app
from backend.ml.assets import pinned_manifest, verify_files
from backend.ml.history import LOOKUP, MySQLHistory, model_version, summarize_mysql
from backend.ml.loader import load_model
from backend.ml.release import LOOKUP_LEVELS, MANIFEST_SHA, MODEL_ID, VERSION
from backend.ml.service import accepted_release
from backend.security.write_policy import WritePolicy
from scripts.import_fitted_history import import_history
from test_government import GOV, ORIGIN, chicago, demo_settings, fixtures, ok

PREDICT = "/api/v1/ml/predict"
STATUS = "/api/v1/ml/model"


@pytest.fixture(scope="session")
def artifacts():
    path = os.getenv("PK_PHASE4_ARTIFACTS")
    if not path and not os.getenv("PK_PHASE4_REQUIRED"):
        pytest.skip("Set PK_PHASE4_ARTIFACTS to the verified Phase 4 release")
    assert path
    return Path(path)


@pytest.fixture(scope="module")
def runtime_artifacts(artifacts, tmp_path_factory):
    directory = tmp_path_factory.mktemp("mysql-model-runtime")
    manifest = pinned_manifest(artifacts)
    (directory / "optimized-model.manifest.json").symlink_to(artifacts / "optimized-model.manifest.json")
    for file in verify_files(artifacts, manifest, offline=False):
        target = directory / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(artifacts / file)
    assert not (directory / "fitted-history.sqlite3").exists()
    return directory


@pytest.fixture(scope="module")
def model_settings(demo_settings, runtime_artifacts):
    return replace(demo_settings, ml_enabled=True, ml_artifacts=str(runtime_artifacts))


@pytest.fixture(scope="module")
def model_client(model_settings):
    with TestClient(create_app(model_settings), base_url=ORIGIN, client=("127.0.0.1", 1234),
                    headers={"Origin": ORIGIN}) as client:
        assert ok(client.get(STATUS))["prediction_ready"]
        yield client


def fixture_request():
    return {"features": accepted_release()["startup"]["features"]}


def test_disabled_status_and_protected_requests(demo_settings):
    with TestClient(create_app(replace(demo_settings, write_policy=WritePolicy())), base_url=ORIGIN,
                    client=("127.0.0.1", 1234)) as public:
        metadata = ok(public.get(STATUS))
        assert metadata["model_id"] == MODEL_ID and metadata["model_version"] == VERSION
        assert not metadata["prediction_ready"] and metadata["verification_status"] == "disabled"
        assert public.get("/citizen").is_success and public.get("/government").is_success
        assert public.post(PREDICT, json=fixture_request()).status_code == 403
    with TestClient(create_app(demo_settings), base_url=ORIGIN, client=("127.0.0.1", 1234)) as client:
        for headers in ({}, {"Origin": "https://other.example"},
                        {"Origin": ORIGIN, "X-Forwarded-For": "127.0.0.1"}):
            assert client.post(PREDICT, headers=headers, json=fixture_request()).status_code == 403
        assert client.post(PREDICT, headers={"Origin": ORIGIN}, json=fixture_request()).status_code == 503
        assert client.post(PREDICT, headers={"Origin": ORIGIN}, json={"unexpected": "x" * 8200}).status_code == 413
    with TestClient(create_app(demo_settings), base_url=ORIGIN, client=("203.0.113.5", 1234)) as client:
        assert client.post(PREDICT, headers={"Origin": ORIGIN}, json=fixture_request()).status_code == 403


def test_hashes_reject_missing_or_changed_payload_before_unpickling(artifacts, runtime_artifacts, demo_settings,
                                                                 tmp_path, monkeypatch):
    import joblib

    assert len(verify_files(artifacts, pinned_manifest(artifacts), offline=True)) == 127
    original_hash = accepted_release()["history_sha256"]
    before = (runtime_artifacts / "trees/119.joblib").resolve()
    (tmp_path / "optimized-model.manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="manifest digest"):
        pinned_manifest(tmp_path)
    monkeypatch.setattr(joblib, "load", lambda *a, **k: pytest.fail("Deserialization ran before all payload checks"))
    with monkeypatch.context() as missing:
        real_open = Path.open
        def missing_shard(path, *args, **kwargs):
            if path.name == "119.joblib":
                raise FileNotFoundError
            return real_open(path, *args, **kwargs)
        missing.setattr(Path, "open", missing_shard)
        with pytest.raises(FileNotFoundError):
            load_model(demo_settings, runtime_artifacts, original_hash)
    with monkeypatch.context() as changed:
        from io import BytesIO
        real_open = Path.open
        changed.setattr(Path, "open", lambda p, *a, **k: BytesIO(b"changed") if p.name == before.name else real_open(p, *a, **k))
        with pytest.raises(ValueError, match="trees/119.joblib"):
            load_model(demo_settings, runtime_artifacts, original_hash)


def test_mysql_lookup_matches_source_boundaries_and_grants(artifacts, demo_settings):
    import numpy as np

    path = artifacts / "fitted-history.sqlite3"
    with transaction(demo_settings) as reader:
        release_id = model_version(reader)
        summary = summarize_mysql(reader, release_id)
    assert summary["sha256"] == accepted_release()["history_sha256"]
    assert {k: v["rows"] for k, v in summary["levels"].items()} == LOOKUP_LEVELS
    query = """SELECT count,total,high_count FROM history WHERE level=? AND key=? AND available<?
               ORDER BY available DESC,ordinal DESC LIMIT 1"""
    assert "available < input.tick" in LOOKUP
    tie_observed = False
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
        with MySQLHistory(demo_settings, release_id).snapshot() as lookup:
            for level in LOOKUP_LEVELS:
                key, instant = source.execute("SELECT key,available FROM history WHERE level=? LIMIT 1", (level,)).fetchone()
                keys, ticks = [key, key, key, key.upper(), "__UNKNOWN__", "é!missing"], [instant, instant + 1, instant - 1, instant + 1, 2**53, 0]
                tied = source.execute("""SELECT key,available FROM history WHERE level=?
                                        GROUP BY key,available HAVING COUNT(*)>1 AND MIN(count)<>MAX(count) LIMIT 1""",
                                      (level,)).fetchone()
                if tied:
                    tie_observed = True
                    keys.append(tied[0])
                    ticks.append(tied[1] + 1)
                expected = [source.execute(query, (level, k, t)).fetchone() or (0, 0, 0) for k, t in zip(keys, ticks)]
                assert expected[1] != (0, 0, 0)
                np.testing.assert_array_equal(lookup.lookup(level, keys, ticks).T, expected)
    assert tie_observed
    for settings in (demo_settings, writer_settings(demo_settings)):
        with transaction(settings) as db, pytest.raises(pymysql.MySQLError) as denied:
            db.execute("UPDATE ml_fitted_history SET high_count=0 WHERE model_version_id=0")
        assert denied.value.args[0] in (1142, 1143)
        with transaction(settings) as db, pytest.raises(pymysql.MySQLError) as denied:
            db.execute("UPDATE ml_model_versions SET model_key='invalid' WHERE id=0")
        assert denied.value.args[0] in (1142, 1143)


def test_partial_release_is_rejected_without_publication(artifacts, test_database):
    assert test_database.database == "project_k_mysql_test"
    with transaction(test_database) as db:
        assert model_version(db) is None
        db.execute("""INSERT INTO ml_model_versions (model_key,release_version,manifest_sha256)
                    VALUES (%s,%s,%s)""", (MODEL_ID, VERSION, MANIFEST_SHA))
    try:
        with pytest.raises(ValueError, match="Incomplete"):
            import_history(test_database, artifacts)
        with transaction(test_database) as db:
            assert summarize_mysql(db, model_version(db))["rows"] == 0
    finally:
        with transaction(test_database) as db:
            db.execute("DELETE FROM ml_model_versions WHERE model_key=%s AND release_version=%s", (MODEL_ID, VERSION))


def test_genuine_startup_and_insufficient_inputs(model_client):
    status = ok(model_client.get(STATUS))
    assert status["verification_status"] == "verified_equivalent"
    assert status["final_feature_count"] == 159
    expected = accepted_release()["startup"]["expected"]
    result = ok(model_client.post(PREDICT, json=fixture_request()))
    assert result["predicted_normalized_severity"] == "S3" and result["predicted_original_severity"] == 4
    assert result["cluster"] == 5
    assert result["class_order"] == [1, 2, 3]
    assert result["raw_class_probabilities"] == pytest.approx(expected["raw_probabilities"], abs=1e-12, rel=0)
    assert result["adjusted_decision_scores"] == [p*w for p,w in zip(result["raw_class_probabilities"], (1, 1.25, 1.25))]
    fault = model_client.post(PREDICT, json={"features": {"State": "CO"}})
    assert fault.status_code == 422 and fault.json()["message"] == "Prediction unavailable — insufficient model inputs."
    original = fixture_request()["features"]
    for invalid in ({"Start_Lat": 91}, {"Start_Lat": True}, {"Temperature(F)": "Infinity"}, {"Severity": 3},
                    {"Start_Time": "2019-05-01T13:00:00.1234567"}, {"Start_Time": "2019-05-01T13:00:00Z"}):
        assert model_client.post(PREDICT, json={"features": {**original, **invalid}}).status_code == 422
    sparse = {key: original[key] for key in ("Start_Time", "Start_Lat", "Start_Lng", "State")}
    sparse.update(Wind_Direction="UNSEEN-CATEGORY", **{"Humidity(%)": 101})
    output = ok(model_client.post(PREDICT, json={"features": sparse}))
    assert len(output["raw_class_probabilities"]) == 3
    assert any("treated as missing" in note for note in output["input_limitations"])


def test_enabled_but_invalid_artifacts_leave_portals_available(demo_settings, tmp_path):
    settings = replace(demo_settings, ml_enabled=True, ml_artifacts=str(tmp_path))
    with TestClient(create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 1234),
                    headers={"Origin": ORIGIN}) as client:
        assert ok(client.get(STATUS))["verification_status"] == "verification_failed"
        assert client.post(PREDICT, json=fixture_request()).status_code == 503
        assert client.get("/api/v1/health").is_success and client.get("/api/v1/ready").is_success


def test_prediction_does_not_mutate_history_and_survives_crud(model_client, demo_settings, fixtures, monkeypatch):
    city = chicago(demo_settings)
    model = model_client.app.state.inference.ready_model
    before_artifacts = verify_files(Path(model_client.app.state.settings.ml_artifacts),
                                    pinned_manifest(Path(model_client.app.state.settings.ml_artifacts)), offline=False)
    baseline = ok(model_client.get(GOV + "/dataset-revision"))
    initial_audit = ok(model_client.get(GOV + "/audit-status"))
    reference = ok(model_client.post(PREDICT, json=fixture_request()))
    assert ok(model_client.get(GOV + "/dataset-revision")) == baseline
    assert ok(model_client.get(GOV + "/audit-status")) == initial_audit
    payload = {"state": "IL", "city_id": city, "latitude": 41.88, "longitude": -87.63,
               "severity": "S1", "description": "Phase 4 isolated CRUD fixture", "request_key": fixtures()}
    created = ok(model_client.post(GOV + "/accidents", json=payload), 201)
    key = created["item"]["id"]
    assert ok(model_client.get(GOV + f"/accidents/{key}"))["severity"] == "S1"
    assert model_client.post(PREDICT, json={"accident_id": key}).status_code == 422
    assert ok(model_client.post(PREDICT, json=fixture_request())) == reference
    assert ok(model_client.get(GOV + "/dataset-revision"))["revision"] == created["revision"]
    with transaction(demo_settings) as db:
        assert summarize_mysql(db, model_version(db))["sha256"] == accepted_release()["history_sha256"]
    assert verify_files(Path(model_client.app.state.settings.ml_artifacts),
                        pinned_manifest(Path(model_client.app.state.settings.ml_artifacts)), offline=False) == before_artifacts

    original, running, unblock = model.predict, Event(), Event()
    def slow(*args, **kwargs):
        running.set()
        assert unblock.wait(5)
        return original(*args, **kwargs)
    monkeypatch.setattr(model, "predict", slow)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(model_client.post, PREDICT, json=fixture_request())
        try:
            assert running.wait(5)
            second = model_client.post(PREDICT, json=fixture_request())
            assert second.status_code == 429 and second.headers["Retry-After"] == "1"
        finally:
            unblock.set()
        assert ok(first.result()) == reference
