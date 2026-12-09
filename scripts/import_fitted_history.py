"""Transactionally publish the verified offline SQLite fitted-history source."""
import argparse
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter

from backend.config import Settings
from backend.database.connection import transaction, migration_settings
from backend.ml.assets import file_sha, pinned_manifest, verify_files
from backend.ml.history import Summary, model_version, summarize_mysql
from backend.ml.release import LOOKUP_LEVELS, MANIFEST_SHA, MODEL_ID, VERSION

HISTORY_FILE = "fitted-history.sqlite3"

SOURCE_ROWS = """SELECT CAST(level AS BLOB),CAST(key AS BLOB),available,ordinal,count,total,high_count
                 FROM history ORDER BY level,key,available DESC,ordinal DESC"""
INSERT = """INSERT INTO ml_fitted_history
            (model_version_id,level,lookup_key,available,ordinal,observation_count,severity_total,high_count)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)"""


def import_history(settings, artifacts):
    started = perf_counter()
    manifest = pinned_manifest(artifacts)
    hashes = verify_files(artifacts, manifest, offline=True)
    verified = perf_counter()
    source_path = artifacts / HISTORY_FILE
    with closing(sqlite3.connect(source_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
        source.execute("PRAGMA query_only=ON")
        fields = [row[1] for row in source.execute("PRAGMA table_info(history)")]
        if fields != ["level", "key", "available", "count", "total", "high_count", "ordinal"]:
            raise ValueError("Unexpected fitted-history source schema")
        source_summary = Summary()
        with transaction(settings) as db:
            db.execute("SELECT GET_LOCK(%s,30) AS acquired", (settings.database + ":fitted-history",))
            if db.fetchone()["acquired"] != 1:
                raise RuntimeError("Unable to acquire fitted release import lock")
            model_id = model_version(db)
            inserted = model_id is None
            if inserted:
                db.execute("INSERT INTO ml_model_versions (model_key,release_version,manifest_sha256) VALUES (%s,%s,%s)",
                           (MODEL_ID, VERSION, MANIFEST_SHA))
                model_id = db.lastrowid
            rows = source.execute(SOURCE_ROWS)
            while batch := rows.fetchmany(2000):
                for row in batch:
                    source_summary.append(row)
                if inserted:
                    db.executemany(INSERT, [(model_id, *row) for row in batch])
            if source_summary.counts != LOOKUP_LEVELS or file_sha(source_path) != hashes[HISTORY_FILE]:
                raise ValueError("Fitted-history source counts or digest disagree with the pinned release")
            reconciled = source_summary.result()
            if summarize_mysql(db, model_id) != reconciled:
                raise ValueError("Incomplete or inconsistent fitted release; no changes published")
    return {"schema": settings.database, "inserted": inserted, "verified_payloads": len(hashes),
            "artifact_verification_seconds": round(verified - started, 3),
            "publication_and_reconciliation_seconds": round(perf_counter() - verified, 3),
            "fitted_history": reconciled}


def demo_migrator(settings):
    if (settings.host, settings.port, settings.database, settings.production) != (
            "127.0.0.1", 33306, "project_k_mysql", False):
        raise SystemExit("Run --demo from an ordinary local Project K shell")
    return replace(settings, database="project_k_mysql_demo", username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    print(json.dumps(import_history(demo_migrator(Settings.from_env()) if args.demo else migration_settings(),
                                    args.artifacts), indent=2))
