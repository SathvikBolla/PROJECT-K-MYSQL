"""Revision-scoped 50 metre matching with indexed SQL and local segment bins."""
from collections import defaultdict
from math import floor

from backend.database.connection import transaction
from backend.routing.geo import bounds, distance, project

CORRIDOR = 50
SEVERITIES = ("S1", "S2", "S3", "Unknown")
MAX_CANDIDATES = 20_000
CELL = .002


def match(points, candidates):
    grid = defaultdict(list)
    along = 0.0
    for a, b in zip(points, points[1:]):
        south, west, north, east = bounds([a, b], CORRIDOR + .1)
        for y in range(floor(south / CELL), floor(north / CELL) + 1):
            for x in range(floor(west / CELL), floor(east / CELL) + 1):
                grid[y, x].append((a, b, along))
        along += distance(a, b)
    found = {}
    for row in candidates:
        lat, lon = row["latitude"], row["longitude"]
        best = min(((d, base + offset)
                    for a, b, base in grid[floor(lat / CELL), floor(lon / CELL)]
                    for d, offset in [project((lon, lat), a, b)]), default=(float("inf"), 0))
        if best[0] <= CORRIDOR + 1e-6:
            key = row["id"]
            if key not in found or best < found[key][0]:
                found[key] = (best, row)
    return [dict(row, distance_m=round(d, 2), along_m=round(along, 2))
            for (d, along), row in sorted(found.values(), key=lambda item: (item[0][1], item[1]["id"]))]


def current_revision(db):
    db.execute("SELECT MAX(id) AS revision FROM dataset_revisions")
    return db.fetchone()["revision"]


def evaluate(settings, routes):
    with transaction(settings) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        db.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        revision = current_revision(db)
        if revision is None:
            return revision, [("unavailable", []) for _ in routes]
        db.execute("SELECT 1 FROM dataset_revisions WHERE operation='historical_import' LIMIT 1")
        if db.fetchone() is None:
            return revision, [("unavailable", []) for _ in routes]
        result = []
        for points in routes:
            south, west, north, east = bounds(points, CORRIDOR + .1)
            db.execute("""SELECT /*+ MAX_EXECUTION_TIME(2500) */ a.id, a.latitude, a.longitude,
                                 a.severity_code AS severity, a.original_severity, a.occurred_at,
                                 a.source_timezone, LEFT(a.description, 500) AS description, a.street,
                                 a.state_code AS state, c.name AS city, a.source_name
                          FROM accidents a FORCE INDEX (ix_accidents_geo)
                          LEFT JOIN cities c ON c.id=a.city_id
                          WHERE a.deleted_at IS NULL AND a.origin='historical'
                            AND a.latitude BETWEEN %s AND %s AND a.longitude BETWEEN %s AND %s
                          LIMIT %s""", (south, north, west, east, MAX_CANDIDATES + 1))
            rows = db.fetchall()
            if len(rows) > MAX_CANDIDATES:
                result.append(("partial", []))
            else:
                matched = match(points, rows)
                for item in matched:
                    if item["occurred_at"]:
                        item["occurred_at"] = item["occurred_at"].isoformat()
                result.append(("matched" if matched else "zero", matched))
        return revision, result


def summary(status, items, metres):
    if status not in {"matched", "zero"}:
        return {"status": status, "total": None, "counts": None, "percentages": None, "per_km": None,
                "advisories": []}
    counts = dict.fromkeys(SEVERITIES, 0)
    advisories = {}
    for item in items:
        severity = item["severity"]
        counts[severity] += 1
        bucket = int(item["along_m"] // 100)
        if bucket not in advisories:
            advisories[bucket] = {"at_m": item["along_m"], "counts": dict.fromkeys(SEVERITIES, 0)}
        advisories[bucket]["counts"][severity] += 1
    n = len(items)
    return {"status": status, "total": n, "counts": counts,
            "percentages": {key: round(value * 100 / n, 2) if n else 0 for key, value in counts.items()},
            "per_km": round(1000 * n / metres, 2), "advisories": list(advisories.values())}
