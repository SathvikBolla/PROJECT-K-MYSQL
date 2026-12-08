"""Run Phase 1 tests plus optional real-data and artifact verification."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from pymysql.cursors import SSDictCursor

from backend.config import ROOT, Settings
from backend.database.connection import transaction
from scripts.import_history import CSV_SHA, SNAPSHOT_SHA, SOURCE, VERSION, file_sha, source_snapshot, summarize_mysql
from scripts.import_roads import SCOPE_FILE, verify
from scripts.verify_model import verify_assets

EXPECTED_COUNTS = {"S1": 132253, "S2": 37480, "S3": 30267}


def verify_historical_rows(db, revision_id, snapshot):
    if file_sha(snapshot) != SNAPSHOT_SHA:
        raise ValueError("Unexpected V12 historical snapshot digest")
    expected = source_snapshot(snapshot)
    with db.connection.cursor(SSDictCursor) as rows:
        rows.execute("""SELECT a.source_id, a.state_code, c.name AS city, a.latitude, a.longitude,
                               a.original_severity, a.source_payload->>'$.record_split' AS split
                        FROM accidents a LEFT JOIN cities c ON c.id=a.city_id
                        WHERE a.revision_id=%s""", (revision_id,))
        for row in rows:
            stored = tuple(row[key] for key in ("state_code", "city", "latitude", "longitude",
                                               "original_severity", "split"))
            if expected.pop(row["source_id"], None) != stored:
                raise ValueError(f"Historical row differs from the pinned snapshot: {row['source_id']}")
    if expected:
        raise ValueError(f"{len(expected)} historical source IDs are missing")
    print("Matched every historical source ID, geography, severity and split to the pinned snapshot")


def verify_data(settings, *, historical_snapshot=None, verify_roads=True):
    scopes = json.loads(SCOPE_FILE.read_text())
    with transaction(settings) as db:
        db.execute("SELECT id, source_sha256 FROM dataset_revisions WHERE source_name=%s AND source_version=%s",
                   (SOURCE, VERSION))
        revision = db.fetchone()
        if not revision or revision["source_sha256"] != CSV_SHA:
            raise ValueError("Missing verified historical revision")
        states, cities, severity = summarize_mysql(db, revision["id"])
        if dict(severity) != EXPECTED_COUNTS or len(states) != 49 or len(cities) != 9270 or sum(states.values()) != 200000:
            raise ValueError("Installed historical scope disagrees with the source")
        db.execute("""SELECT COUNT(*) AS n FROM accidents WHERE revision_id=%s AND (
            origin<>'historical' OR source_name<>%s OR source_id IS NULL OR source_payload IS NULL
            OR severity_code<>CASE original_severity WHEN 2 THEN 'S1' WHEN 3 THEN 'S2' WHEN 4 THEN 'S3'
                ELSE 'Unknown' END OR deleted_at IS NOT NULL)""", (revision["id"], SOURCE))
        if db.fetchone()["n"]:
            raise ValueError("Historical provenance, active status or severity mismatch")
        print(f"Verified {sum(states.values())} historical rows, {len(states)} state codes, {len(cities)} state/city groups")
        if historical_snapshot:
            verify_historical_rows(db, revision["id"], historical_snapshot)
        if not verify_roads:
            return
        for scope in scopes.values():
            db.execute("""SELECT r.id FROM road_extracts r JOIN cities c ON c.id=r.city_id
                          WHERE c.state_code=%s AND c.name=%s""", (scope["state"], scope["city"]))
            extract = db.fetchone()
            if not extract:
                raise ValueError(f"Missing road extract: {scope['city']}")
            result = verify(db, extract["id"])
            print(f"{scope['city']}: {result['nodes']} nodes, {result['directed_edges']} edges, "
                  f"{result['locations']} verified locations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-installed-data", action="store_true")
    parser.add_argument("--model-artifacts", type=Path)
    parser.add_argument("--historical-snapshot", type=Path, help="Compare every historical row to the pinned SQLite snapshot")
    parser.add_argument("--road-pbfs", type=Path, help="Verify the pilot graphs, locations and restriction inventory")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, check=True)
    if args.verify_installed_data or args.historical_snapshot:
        verify_data(Settings.from_env(), historical_snapshot=args.historical_snapshot,
                    verify_roads=args.road_pbfs is None)
    if args.road_pbfs:
        from scripts.verify_catalogue import audit

        rows, reports = audit(Settings.from_env(), args.road_pbfs)
        print(f"Verified {len(rows)} location candidates across {len(reports)} road extracts")
        for scope, report in reports.items():
            print(scope, report["catalogue_status"])
    if args.model_artifacts:
        print(json.dumps(verify_assets(args.model_artifacts), indent=2))
