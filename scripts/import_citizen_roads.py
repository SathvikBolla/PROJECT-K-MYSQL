"""Build automatic Citizen choices from original coordinates in Census TIGER road lines."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from time import sleep

import numpy as np
from pymysql import InterfaceError, OperationalError
from scipy.spatial import cKDTree
import shapefile
from shapely import covers, make_valid, points
from shapely.geometry import shape

from backend.config import ROOT
from backend.database.connection import connect, transaction
from backend.routing.geography import GEOGRAPHY_TABLES, US_STATES
from scripts.bootstrap_database import local_settings
from scripts.import_us_geography import records, upsert
from scripts.migrate import migrate
from scripts.setup_government_demo import DEMO_DB, DEMO_READER

EARTH_M = 6_371_008.8
MAX_CHOICES = 18
NEAR_M = 2200
ROAD_TYPES = {"S1200", "S1400"}


def digest(file):
    with file.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def catalogue_boundaries(directory):
    boundaries = defaultdict(dict)
    for kind, filename in (("place", "place"), ("town", "cousub")):
        path = directory / "boundaries" / f"cb_2025_us_{filename}_500k.zip"
        with shapefile.Reader(str(path)) as source:
            for record in source.iterShapeRecords():
                fields = record.record.as_dict()
                state = fields["STUSPS"]
                if state in US_STATES:
                    geometry = make_valid(shape(record.shape.__geo_interface__))
                    boundaries[state][f'{kind}:{fields["GEOID"]}'] = geometry
    return boundaries


def road_vertices(archives):
    # Local street files are read first. For coincident road aliases prefer their
    # named, more local representation. Every retained coordinate is a source vertex.
    grid = {}
    for archive in archives:
        with shapefile.Reader(str(archive), encodingErrors="replace") as source:
            for record in source.iterShapeRecords(fields=["LINEARID", "FULLNAME", "MTFCC"]):
                feature, name, road_class = record.record
                if road_class not in ROAD_TYPES or not feature:
                    continue
                metadata = (name.strip(), archive.name, feature)
                for point in record.shape.points:
                    lon, lat = point
                    cell = (int(lon * 1500), int(lat * 1500))
                    previous = grid.get(cell)
                    if previous is None or (not previous[1][0] and metadata[0]):
                        grid[cell] = (point, metadata)
    return dict(grid.values())


def sphere(coords):
    lon, lat = np.radians(coords).T
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat))) * EARTH_M


def localities(db, state):
    db.execute("""SELECT id,longitude,latitude FROM citizen_geographies WHERE state_code=%s
                  UNION ALL
                  SELECT CONCAT('history:',c.id),AVG(a.longitude),AVG(a.latitude)
                  FROM cities c LEFT JOIN citizen_geography_links l ON l.city_id=c.id
                  JOIN accidents a ON a.city_id=c.id AND a.state_code=c.state_code AND a.origin='historical'
                  WHERE c.state_code=%s AND l.city_id IS NULL GROUP BY c.id
                  ORDER BY id""", (state, state))
    return db.fetchall()


def selected_vertices(geometry, candidates, coords, vectors, distances):
    if geometry is None:
        inside = np.zeros(candidates.size, dtype=bool)
    else:
        inside = covers(geometry, points(coords[candidates]))
    # Administrative matches outrank proximity. Small gaps along a route are
    # capped to avoid offering several practically identical road snaps.
    chosen = []
    eligible = np.ones(candidates.size, dtype=bool)
    for nearby in (False, True):
        subset = ~inside & (distances <= NEAR_M) if nearby else inside
        available = np.flatnonzero(eligible & subset)
        while available.size:
            vertex = candidates[available[0]]
            chosen.append((vertex, nearby))
            if len(chosen) == MAX_CHOICES:
                return chosen
            diff = vectors[candidates] - vectors[vertex]
            eligible &= np.einsum("ij,ij->i", diff, diff) >= 75**2
            available = available[eligible[available]]
        if not nearby and len(chosen) >= 10:
            break
    return chosen


def build(state, places, boundaries, vertices):
    coordinates = list(vertices)
    coords = np.array(coordinates)
    vectors = sphere(coords)
    tree = cKDTree(vectors)
    place_vectors = sphere([(row["longitude"], row["latitude"]) for row in places])
    road_rows, choices, deficits = {}, [], []
    for start in range(0, len(places), 384):
        group = places[start:start+384]
        distances, nearest = tree.query(place_vectors[start:start+len(group)], k=min(384, len(vertices)),
                                        distance_upper_bound=18_000)
        for city, candidates, metres in zip(group, nearest, distances, strict=True):
            if candidates.ndim == 0:
                candidates, metres = np.atleast_1d(candidates), np.atleast_1d(metres)
            valid = np.isfinite(metres)
            selection = selected_vertices(boundaries.get(city["id"]), candidates[valid], coords, vectors, metres[valid])
            if len(selection) < MAX_CHOICES:
                deficits.append({"id": city["id"], "longitude": city["longitude"], "latitude": city["latitude"],
                                 "road_choices": len(selection)})
            for order, (vertex, nearby) in enumerate(selection, 1):
                lon, lat = coordinates[vertex]
                if vertex not in road_rows:
                    point_id = sha256(f"{state}:{lat.hex()}:{lon.hex()}".encode()).digest()[:16]
                    road_rows[vertex] = (point_id, state, lat, lon, *vertices[lon, lat])
                choices.append((city["id"], order, road_rows[vertex][0], nearby))
    return list(road_rows.values()), choices, deficits


def replace_state_roads(db, schema, state, sources, road_rows, choices):
    db.execute(f"""DELETE c FROM {schema}.citizen_road_points p FORCE INDEX (ix_road_points_nearby)
                   STRAIGHT_JOIN {schema}.citizen_road_choices c FORCE INDEX (ix_road_choice_point)
                   ON c.point_id=p.id WHERE p.state_code=%s""", (state,))
    db.execute(f"DELETE FROM {schema}.citizen_road_points WHERE state_code=%s", (state,))
    upsert(db, f"{schema}.citizen_road_points",
           ("id", "state_code", "latitude", "longitude", "road_name", "source_file", "source_feature"), road_rows)
    upsert(db, f"{schema}.citizen_road_choices", ("geography_id", "position", "point_id", "nearby"), choices)
    upsert(db, f"{schema}.citizen_road_imports", ("state_code", "source_digests"),
           [(state, json.dumps(sources, sort_keys=True))])


def save(settings, state, sources, road_rows, choices, demo=False):
    for attempt in range(3):
        try:
            with transaction(settings) as db:
                db.execute("SELECT GET_LOCK(%s,15) AS acquired", (f"{settings.database}:citizen-roads",))
                if db.fetchone()["acquired"] != 1:
                    raise OperationalError(1205, f"Could not lock the {state} road import")
                replace_state_roads(db, settings.database, state, sources, road_rows, choices)
                if demo:
                    replace_state_roads(db, DEMO_DB, state, sources, road_rows, choices)
            return
        except (InterfaceError, OperationalError) as error:
            if attempt == 2 or not error.args or error.args[0] not in {0, 1205, 1213, 2006, 2013}:
                raise
            print(f"Retrying rolled-back {state} catalogue transaction", flush=True)
            sleep(2 ** attempt)


def grant(settings, reader):
    migrate(settings)
    with connect(settings, database=False) as connection, connection.cursor() as db:
        for table in GEOGRAPHY_TABLES:
            db.execute(f"GRANT SELECT ON {settings.database}.{table} TO %s@'%%'", (reader,))


def prepare(root, directory, state, fips, boundaries):
    primary = directory / "prisecroads" / f"tl_2025_{fips}_prisecroads.zip"
    if not primary.is_file():
        raise FileNotFoundError(primary)
    county_files = sorted((directory / "roads").glob(f"tl_2025_{fips}???_roads.zip"))
    archives = [*county_files, primary]
    source_digests = {file.name: digest(file) for file in archives}
    with transaction(root) as db:
        places = localities(db, state)
    vertices = road_vertices(archives)
    road_rows, choices, deficits = build(state, places, boundaries[state], vertices)
    counts = Counter(row["road_choices"] for row in deficits)
    counts[MAX_CHOICES] = len(places)-len(deficits)
    report = {"state": state, "places": len(places), "choice_counts": dict(sorted(counts.items())),
              "distinct_road_points": len(road_rows), "road_choices": len(choices), "sources": source_digests,
              "deficits": deficits}
    return report, road_rows, choices


def publish(root, directory, prepared, demo):
    report, road_rows, choices = prepared
    state = report["state"]
    save(root, state, report["sources"], road_rows, choices, demo=demo)
    reports = directory / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{state}.json").write_text(json.dumps(report, separators=(",", ":")) + "\n")
    print(f"{state}: {report['places']} places, {len(road_rows)} real road points, "
          f"{len(choices)} choices, {report['choice_counts'].get(0, 0)} without road choices", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data/us-road-points")
    parser.add_argument("--states", nargs="+", choices=sorted(US_STATES), default=sorted(US_STATES))
    parser.add_argument("--demo", action="store_true", help="Also refresh the already provisioned demo schema")
    args = parser.parse_args()
    root = replace(local_settings(), username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    targets = [(root, "project_k_app")]
    if args.demo:
        targets.append((replace(root, database=DEMO_DB), DEMO_READER))
    for target, reader in targets:
        grant(target, reader)
    fips = {row["USPS"]: row["GEOID"] for row in records(ROOT / "data/us-geography/state.zip")}
    boundaries = catalogue_boundaries(args.directory)
    for state in args.states:
        prepared = prepare(root, args.directory, state, fips[state], boundaries)
        publish(root, args.directory, prepared, args.demo)


if __name__ == "__main__":
    main()
