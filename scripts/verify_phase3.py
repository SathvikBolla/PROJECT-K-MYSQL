"""Run Phase 1–3 regression plus operational data and frozen artifact verification."""
import argparse
import csv
from itertools import zip_longest
import json
import os
from pathlib import Path
import subprocess
import sys

from pymysql.cursors import SSDictCursor

from backend.config import Settings
from backend.database.connection import read_snapshot, transaction
from backend.routing.catalogue import eligible, pilot_city
from backend.routing.store import PILOTS
from scripts.import_history import CSV_SHA, file_sha


def verify_operational_payload(settings, csv_path):
    if settings.database != "project_k_mysql" or file_sha(csv_path) != CSV_SHA:
        raise ValueError("Use the operational schema and pinned V12 history CSV")
    with csv_path.open(encoding="utf-8-sig", newline="") as raw, transaction(settings) as db:
        read_snapshot(db)
        with db.connection.cursor(SSDictCursor) as rows:
            rows.execute("""SELECT source_id, source_payload, version, deleted_at, change_actor
                            FROM accidents WHERE origin='historical' ORDER BY id""")
            count = 0
            for count, (source, record) in enumerate(zip_longest(csv.DictReader(raw), rows), 1):
                if (not source or not record or record["source_id"] != source["ID"] or
                        json.loads(record["source_payload"])["columns"] != source or record["version"] != 1 or
                        record["deleted_at"] is not None or record["change_actor"] is not None):
                    raise ValueError(f"Historical source payload or lifecycle differs at row {count}")
        if count != 200000:
            raise ValueError(f"Expected 200000 original observations, found {count}")
        proven = {}
        for state, name in PILOTS:
            db.execute("SELECT id FROM cities WHERE state_code=%s AND name=%s", (state, name))
            proven[name] = len(eligible(db, pilot_city(db, db.fetchone()["id"])))
        if sum(proven.values()) != 112:
            raise ValueError(f"Unexpected validated routing inventory {proven}")
    print(f"Matched all {count} original CSV payloads, IDs and lifecycle fields")
    print(f"Verified {sum(proven.values())} live routing locations: {proven}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical-snapshot", type=Path, required=True)
    parser.add_argument("--historical-csv", type=Path, required=True)
    parser.add_argument("--road-pbfs", type=Path, required=True)
    parser.add_argument("--model-artifacts", type=Path, required=True)
    args = parser.parse_args()
    subprocess.run(
        [sys.executable, "-m", "scripts.verify_phase1", "--verify-installed-data",
         "--historical-snapshot", str(args.historical_snapshot), "--road-pbfs", str(args.road_pbfs),
         "--model-artifacts", str(args.model_artifacts)],
        env=dict(os.environ, PK_PHASE3_REQUIRED="1"),
        check=True,
    )
    verify_operational_payload(Settings.from_env(), args.historical_csv)
