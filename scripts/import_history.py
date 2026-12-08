"""Import the verified 200k V12 CSV and reconcile it with the frozen V12 snapshot."""
import argparse
from collections import Counter
from contextlib import closing
import csv
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from time import perf_counter

from backend.database.connection import migration_settings, transaction
from backend.services.revisions import add_audit, add_revision

SOURCE = "us-accidents"
VERSION = "us-accidents-last-200k-v1"
CSV_SHA = "dd6754879e389a6e4510b7dd2ac07c4c238a834bed16cade6f7963a80bcd77ef"
SNAPSHOT_SHA = "dc6e5f6a573b40a918bce1e354e0b5fa59d8ad6dd4bcbdebdd04c78ed9fbea0d"
BATCH = 1000
STATE_NAMES = """AL Alabama|AK Alaska|AZ Arizona|AR Arkansas|CA California|CO Colorado|CT Connecticut|DE Delaware|DC District of Columbia|FL Florida|GA Georgia|HI Hawaii|ID Idaho|IL Illinois|IN Indiana|IA Iowa|KS Kansas|KY Kentucky|LA Louisiana|ME Maine|MD Maryland|MA Massachusetts|MI Michigan|MN Minnesota|MS Mississippi|MO Missouri|MT Montana|NE Nebraska|NV Nevada|NH New Hampshire|NJ New Jersey|NM New Mexico|NY New York|NC North Carolina|ND North Dakota|OH Ohio|OK Oklahoma|OR Oregon|PA Pennsylvania|RI Rhode Island|SC South Carolina|SD South Dakota|TN Tennessee|TX Texas|UT Utah|VT Vermont|VA Virginia|WA Washington|WV West Virginia|WI Wisconsin|WY Wyoming"""
STATES = dict(item.split(" ", 1) for item in STATE_NAMES.split("|"))
INSERT_ACCIDENT = """INSERT INTO accidents (
    state_code, city_id, severity_code, original_severity, origin, source_id, source_name, revision_id,
    latitude, longitude, end_latitude, end_longitude, occurred_at, ended_at, source_timezone,
    description, street, county, postal_code, weather_condition, source_payload
) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""


def file_sha(path):
    hash_object = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hash_object.update(chunk)
    return hash_object.hexdigest()


def normalized_severity(original):
    return {2: "S1", 3: "S2", 4: "S3"}.get(original, "Unknown")


def coordinates(latitude, longitude):
    lat, lon = float(latitude), float(longitude)
    if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("coordinates out of bounds")
    return lat, lon


def timestamp(value):
    # The source supplies local wall-clock time separately from its timezone.
    return datetime.fromisoformat(value[:26]) if value else None


def parse(row, source_id, snapshot, city_ids, revision_id, optional_issues):
    state, city, lat, lon, original, split = snapshot
    if not source_id or state not in STATES:
        raise ValueError("missing source id or unrecognized state")
    csv_lat, csv_lon = coordinates(row["Start_Lat"], row["Start_Lng"])
    if (row["State"], row["City"] or None, int(row["Severity"]) if row["Severity"] else None) != (state, city, original):
        raise ValueError("state, city or severity differs from frozen snapshot")
    if not (math.isclose(csv_lat, lat, abs_tol=1e-8, rel_tol=0) and math.isclose(csv_lon, lon, abs_tol=1e-8, rel_tol=0)):
        raise ValueError("start coordinates differ from frozen snapshot")
    end_lat, end_lon = None, None
    if row["End_Lat"] or row["End_Lng"]:
        try:
            end_lat, end_lon = coordinates(row["End_Lat"], row["End_Lng"])
        except ValueError:
            optional_issues["invalid_end_coordinate_pair_retained_in_source_payload"] += 1
    nullable = lambda column: row[column] or None
    return (
        state, city_ids.get((state, city)), normalized_severity(original), original, "historical", source_id, SOURCE,
        revision_id, lat, lon, end_lat, end_lon, timestamp(row["Start_Time"]), timestamp(row["End_Time"]),
        nullable("Timezone"), nullable("Description"), nullable("Street"), nullable("County"),
        nullable("Zipcode"), nullable("Weather_Condition"),
        json.dumps({"columns": row, "record_split": split}, ensure_ascii=False),
    )


def source_snapshot(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only = ON")
        version, expected = db.execute("SELECT dataset_version, eligible_count FROM release").fetchone()
        records = {row[0]: row[1:] for row in db.execute(
            "SELECT record_id, State, City, Start_Lat, Start_Lng, recorded_severity, record_split FROM records"
        )}
    if version != VERSION or len(records) != expected or expected != 200_000:
        raise ValueError("snapshot identity or eligible count mismatch")
    return records


def summarize_mysql(db, revision_id):
    db.execute("""SELECT a.state_code AS state, c.name AS city, a.severity_code AS severity, COUNT(*) AS records
                  FROM accidents a LEFT JOIN cities c ON c.id=a.city_id
                  WHERE a.revision_id=%s AND a.origin='historical' AND a.source_name=%s
                  GROUP BY a.state_code, c.name, a.severity_code
                  ORDER BY a.state_code, c.name, a.severity_code""", (revision_id, SOURCE))
    states, cities, severity = Counter(), {}, Counter()
    for row in db:
        scope = (row["state"], row["city"])
        cities.setdefault(scope, Counter())[row["severity"]] += row["records"]
        states[row["state"]] += row["records"]
        severity[row["severity"]] += row["records"]
    return states, cities, severity


def do_import(settings, csv_path, snapshot_path):
    started = perf_counter()
    if file_sha(csv_path) != CSV_SHA or file_sha(snapshot_path) != SNAPSHOT_SHA:
        raise ValueError("Source hashes must match the verified V12 release")
    frozen = source_snapshot(snapshot_path)
    expected = {}
    for state, city, _, _, original, _ in frozen.values():
        expected.setdefault((state, city), Counter())[normalized_severity(original)] += 1

    seen, rejected, duplicates = set(), [], []
    inserted = source_rows = 0
    optional_issues = Counter()
    with transaction(settings) as db:
        db.execute("SELECT GET_LOCK(%s, 30) AS acquired", (settings.database + ":historical",))
        if db.fetchone()["acquired"] != 1:
            raise RuntimeError("Could not lock the historical import")
        db.execute("SELECT id, source_sha256 FROM dataset_revisions WHERE source_name=%s AND source_version=%s",
                   (SOURCE, VERSION))
        existing = db.fetchone()
        if existing and existing["source_sha256"] != CSV_SHA:
            raise ValueError("Existing release has a different source digest")
        if existing:
            revision_id = existing["id"]
            states, scopes, severity = summarize_mysql(db, revision_id)
            source_rows = len(frozen)
        else:
            db.executemany("INSERT INTO states (code, name) VALUES (%s,%s) AS new_state ON DUPLICATE KEY UPDATE name=new_state.name",
                           [(code, STATES[code]) for code in sorted({key[0] for key in expected})])
            db.executemany("INSERT INTO cities (state_code, name) VALUES (%s,%s) ON DUPLICATE KEY UPDATE id=id",
                           sorted(key for key in expected if key[1] is not None))
            db.execute("SELECT state_code, name, id FROM cities")
            city_ids = {(r["state_code"], r["name"]): r["id"] for r in db}
            revision_id = add_revision(db, "historical_import", source_name=SOURCE, version=VERSION, digest=CSV_SHA)
            pending = []
            with csv_path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                for row in reader:
                    source_rows += 1
                    source_id = row["ID"]
                    if source_id in seen:
                        duplicates.append({"line": reader.line_num, "source_id": source_id})
                        continue
                    seen.add(source_id)
                    try:
                        values = parse(row, source_id, frozen[source_id], city_ids, revision_id, optional_issues)
                    except (ValueError, KeyError) as exc:
                        rejected.append({"line": reader.line_num, "source_id": source_id, "reason": str(exc)})
                        continue
                    pending.append(values)
                    if len(pending) == BATCH:
                        inserted += db.executemany(INSERT_ACCIDENT, pending)
                        pending.clear()
                if pending:
                    inserted += db.executemany(INSERT_ACCIDENT, pending)
            states, scopes, severity = summarize_mysql(db, revision_id)
            add_audit(db, "import", "accidents", revision_id=revision_id, details={"inserted": inserted})
        verified_count = sum(states.values())
        reconciled = scopes == expected and source_rows == verified_count and not rejected and not duplicates
        if not reconciled:
            db.connection.rollback()

    return {
        "source": SOURCE, "version": VERSION, "csv_sha256": CSV_SHA, "snapshot_sha256": SNAPSHOT_SHA,
        "source_rows": source_rows, "snapshot_rows": len(frozen), "reconciled": reconciled,
        "imported": inserted if reconciled else 0,
        "already_present": verified_count if existing and reconciled else 0,
        "duplicate_source_rows": len(duplicates), "duplicates": duplicates, "rejected_rows": len(rejected),
        "quarantine": rejected, "optional_normalization_issues": optional_issues,
        "severity": {key: severity[key] for key in ("S1", "S2", "S3", "Unknown")},
        "states": dict(states), "state_city": [
            {"state": state, "city": city, "records": sum(counts.values()), "severity": dict(counts)}
            for (state, city), counts in scopes.items()
        ],
        "elapsed_seconds": round(perf_counter() - started, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    options = parser.parse_args()
    report = do_import(migration_settings(), options.csv, options.snapshot)
    options.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k not in {"state_city", "states", "duplicates", "quarantine"}}))
    return 0 if report["reconciled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
