"""Count exact automatically offered points for every Citizen geography in MySQL."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from dotenv import dotenv_values
from pymysql.cursors import SSDictCursor

from backend.config import ROOT, Settings
from backend.database.connection import read_snapshot, transaction
from backend.routing.geography import US_STATES, cities
from scripts.setup_government_demo import DEMO_DB, DEMO_READER

# Keep the exact-coordinate deduplication and per-source limits aligned with
# automatic_locations, including V12's frequency order for historical points.
COORDINATES = """
WITH city_keys AS (
    SELECT c.id,COALESCE(l.geography_id,CONCAT('history:',c.id)) AS geography_id
    FROM cities c LEFT JOIN citizen_geography_links l ON l.city_id=c.id WHERE c.state_code=%s
), historical AS (
    SELECT k.geography_id,a.latitude,a.longitude,ROW_NUMBER() OVER (
        PARTITION BY k.geography_id ORDER BY COUNT(*) DESC,a.latitude,a.longitude) AS n
    FROM city_keys k JOIN accidents a ON a.city_id=k.id AND a.state_code=%s
    WHERE a.origin='historical' AND a.deleted_at IS NULL AND a.latitude BETWEEN -85 AND 85
          AND a.latitude<>0 AND a.longitude<>0
    GROUP BY k.geography_id,a.latitude,a.longitude
), saved AS (
    SELECT k.geography_id,l.latitude,l.longitude,ROW_NUMBER() OVER (
        PARTITION BY k.geography_id ORDER BY l.name,l.id) AS n
    FROM city_keys k JOIN locations l ON l.city_id=k.id AND l.active
)
SELECT c.geography_id,p.latitude,p.longitude
FROM citizen_road_points p JOIN citizen_road_choices c ON c.point_id=p.id WHERE p.state_code=%s
UNION DISTINCT
SELECT geography_id,latitude,longitude FROM historical WHERE n<=50
UNION DISTINCT
SELECT geography_id,latitude,longitude FROM saved WHERE n<=250
"""


def report(settings, gaps=None):
    counts_by_state = {}
    distinct = set()
    total = Counter()
    with transaction(settings) as db:
        read_snapshot(db)
        db.execute("SELECT state_code,source_digests FROM citizen_road_imports ORDER BY state_code")
        imports = {row["state_code"]: json.loads(row["source_digests"]) for row in db.fetchall()}
        for state in sorted(US_STATES):
            localities = cities(db, state)
            counts = dict.fromkeys((row["id"] for row in localities), 0)
            with db.connection.cursor(SSDictCursor) as items:
                items.execute(COORDINATES, (state, state, state))
                for row in items:
                    place, lat, lon = row["geography_id"], row["latitude"], row["longitude"]
                    if place not in counts or not (-85 <= lat <= 85 and -180 <= lon <= 180):
                        raise ValueError(f"Invalid point assignment for {state} {place}")
                    counts[place] += 1
                    distinct.add((lat, lon))
            stats = {
                "cities": len(counts), "cities_with_options": sum(n > 0 for n in counts.values()),
                "cities_with_at_least_two": sum(n >= 2 for n in counts.values()),
                "cities_with_at_least_ten": sum(n >= 10 for n in counts.values()),
                "cities_with_fewer_than_two": sum(n < 2 for n in counts.values()),
                "city_point_choices": sum(counts.values()),
            }
            counts_by_state[state] = stats
            total.update(stats)
            if gaps is not None:
                for row in localities:
                    count = counts[row["id"]]
                    if count >= 2:
                        continue
                    if row["id"].startswith("history:"):
                        db.execute("""SELECT AVG(latitude) AS latitude, AVG(longitude) AS longitude
                                      FROM accidents WHERE city_id=%s AND state_code=%s
                                      AND origin='historical'""", (int(row["id"].split(":")[1]), state))
                        row.update(db.fetchone())
                    gaps.append(dict(state=state, count=count, **row))
        db.execute("SELECT COUNT(*) AS n FROM citizen_road_points")
        road_points = db.fetchone()["n"]
    return {"schema": settings.database, "totals": dict(total) | {"distinct_coordinates": len(distinct)},
            "materialized_road_points": road_points, "state_counts": counts_by_state,
            "states_with_road_imports": len(imports), "road_archives": sum(len(files) for files in imports.values()),
            "local_street_archives": sum(name.endswith("_roads.zip") for files in imports.values() for name in files)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Read the protected demo schema")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--gaps", type=Path, help="Also export each locality with fewer than two choices")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.demo:
        env = dotenv_values(ROOT / ".env.phase3-demo")
        if env.get("PK_DB_NAME") != DEMO_DB or env.get("PK_DB_USER") != DEMO_READER:
            raise SystemExit("Set up the isolated demo first")
        settings = replace(settings, database=DEMO_DB, username=DEMO_READER, password=env["PK_DB_PASSWORD"])
    gaps = [] if args.gaps else None
    result = report(settings, gaps)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    if args.gaps:
        args.gaps.write_text(json.dumps(gaps, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "state_counts"}, indent=2))


if __name__ == "__main__":
    main()
