"""Read-only audit of the frozen pilot graphs, their source PBFs and named locations."""
import argparse
from collections import Counter
import csv
import json
from math import cos, radians
from pathlib import Path
import re

import osmium

from backend.config import Settings
from backend.database.connection import transaction
from scripts.import_history import coordinates, file_sha
from scripts.import_roads import LOCAL_HIGHWAYS, SCOPE_FILE, batches, distance_m, inside, public_place, verify

BASELINES = {
    "los-angeles": ("e469db294144fa8bfd039a49cd0cff36d39e85b081b280ff806f91721af27e85", 649347, 1280199, 40, 15092),
    "chicago": ("b760cac2e57fdbfd98dcb9ed8ed38325ae64e245cd898349bf5664e807f2abd8", 466977, 941785, 70, 3181),
    "fort-collins": ("76b976955ed6cb0e0ed55a7523474310692a0d929a7a67d79b943d6a16c5a7cb", 79415, 158172, 9, 240),
}
SNAP_LIMIT = 150
REVIEW_DISTANCE = 100


def inspect_pbf(path, scope):
    with osmium.io.Reader(str(path)) as reader:
        header = reader.header()
        box = header.box()
        source_bounds = (box.bottom_left.lat, box.bottom_left.lon, box.top_right.lat, box.top_right.lon)
        timestamp = header.get("osmosis_replication_timestamp")
    filters = osmium.filter.KeyFilter("amenity", "railway", "tourism", "barrier")
    places, barriers = {}, {}
    for item in osmium.FileProcessor(str(path), osmium.osm.NODE).with_filter(filters):
        if item.location.valid():
            point = coordinates(item.location.lat, item.location.lon)
            if inside(point, scope["bounds"]) and "barrier" in item.tags:
                barriers[item.id] = item.tags["barrier"]
            if inside(point, scope["catalogue_bounds"]) and public_place(item.tags):
                places[f"node/{item.id}"] = (item.tags["name"].strip(), point)
    return source_bounds, timestamp, places, barriers


def nearest_road_node(db, extract, point):
    lat, lon = point
    lat_delta = SNAP_LIMIT / 110000
    lon_delta = lat_delta / cos(radians(lat))
    db.execute("""SELECT n.osm_node_id, n.latitude, n.longitude FROM road_nodes n
        WHERE n.extract_id=%s AND n.latitude BETWEEN %s AND %s AND n.longitude BETWEEN %s AND %s
        AND (EXISTS (SELECT 1 FROM road_edges e WHERE e.extract_id=n.extract_id AND e.from_node=n.osm_node_id
                     AND e.tags->>'$.highway' IN %s)
          OR EXISTS (SELECT 1 FROM road_edges e WHERE e.extract_id=n.extract_id AND e.to_node=n.osm_node_id
                     AND e.tags->>'$.highway' IN %s))""",
               (extract, lat - lat_delta, lat + lat_delta, lon - lon_delta, lon + lon_delta,
                LOCAL_HIGHWAYS, LOCAL_HIGHWAYS))
    metres, node_id = min(((distance_m(point, (row["latitude"], row["longitude"])), row["osm_node_id"])
                           for row in db), default=(float("inf"), None))
    return (metres, node_id) if metres <= SNAP_LIMIT else (None, None)


def classify(rows):
    names, coordinates_seen = {}, {}
    for row in sorted(rows, key=lambda item: (item["snap_distance_m"], item["source_id"])):
        key = " ".join(re.findall(r"[^\W_]+", row["name"].casefold()))
        point = (row["latitude"], row["longitude"])
        near = next((peer for peer in names.get(key, [])
                     if distance_m(point, (peer["latitude"], peer["longitude"])) <= REVIEW_DISTANCE), None)
        duplicate = coordinates_seen.get(point) or near
        if duplicate:
            row.update(status="review", reason=f'Possible duplicate of {duplicate["source_id"]}')
        elif row["snap_distance_m"] > REVIEW_DISTANCE:
            row.update(status="review", reason="Road snap exceeds 100 metres")
        elif row["boundary_distance_m"] <= SNAP_LIMIT:
            row.update(status="review", reason="Snapped road node near effective extract edge")
        else:
            row.update(status="recommended", reason="Verified source and connected road snap")
        names.setdefault(key, []).append(row)
        coordinates_seen.setdefault(point, row)


def verify_locations(db, extract, scope, effective_bounds, places):
    db.execute("""SELECT l.source_id, l.source_name, l.name, l.latitude, l.longitude,
                         l.road_node, l.snap_distance_m, l.city_id, x.city_id AS extract_city_id,
                         n.latitude AS road_lat, n.longitude AS road_lon
                  FROM locations l JOIN road_extracts x ON x.id=l.extract_id
                  JOIN road_nodes n ON n.extract_id=x.id AND n.osm_node_id=l.road_node
                  WHERE l.extract_id=%s AND l.active ORDER BY l.source_id""", (extract,))
    rows = db.fetchall()
    seen = set()
    for row in rows:
        source = row["source_id"]
        point = coordinates(row["latitude"], row["longitude"])
        road_point = coordinates(row["road_lat"], row["road_lon"])
        if (source in seen or row["source_name"] != "OpenStreetMap" or row["city_id"] != row["extract_city_id"]
                or places.get(source) != (row["name"], point) or not inside(road_point, effective_bounds)):
            raise ValueError(f"Invalid location provenance, bounds or city relationship: {source}")
        seen.add(source)
        snap_m, nearest = nearest_road_node(db, extract, point)
        if nearest != row["road_node"] or snap_m is None or abs(snap_m - row["snap_distance_m"]) > .01:
            raise ValueError(f"Stored location snap differs from the nearest eligible node: {source}")
        lat, lon = road_point
        south, west, north, east = effective_bounds
        row["boundary_distance_m"] = round(min(distance_m(road_point, p) for p in
                                              ((south, lon), (north, lon), (lat, west), (lat, east))), 2)
        row["snap_distance_m"] = round(snap_m, 2)
    classify(rows)
    for source in sorted(places.keys() - seen):
        name, point = places[source]
        snap_m, nearest = nearest_road_node(db, extract, point)
        rows.append({"source_id": source, "source_name": "OpenStreetMap", "name": name,
                     "latitude": point[0], "longitude": point[1], "road_node": nearest,
                     "snap_distance_m": round(snap_m, 2) if snap_m is not None else None,
                     "status": "unsupported", "reason": "Outside verified catalogue component" if nearest else
                     "No eligible road node within 150 metres"})
    return [{"state": scope["state"], "city": scope["city"], **row} for row in rows]


def inspect_restrictions(db, extract, barriers):
    db.execute("SELECT DISTINCT osm_way_id FROM road_edges WHERE extract_id=%s", (extract,))
    ways = {row["osm_way_id"] for row in db}
    db.execute("SELECT tags, members FROM road_restrictions WHERE extract_id=%s", (extract,))
    relations = db.fetchall()
    via_nodes = set()
    for row in relations:
        row["members"] = json.loads(row["members"])
        row["tags"] = json.loads(row["tags"])
        via_nodes.update(m["id"] for m in row["members"] if m["type"] == "n" and m["role"] == "via")
    node_ids = set()
    for group in batches(sorted(via_nodes | barriers.keys())):
        db.execute("SELECT osm_node_id FROM road_nodes WHERE extract_id=%s AND osm_node_id IN %s", (extract, group))
        node_ids.update(row["osm_node_id"] for row in db)

    relation_types, relation_keys, relation_counts = Counter(), Counter(), Counter()
    for row in relations:
        members, tags = row["members"], row["tags"]
        relation_types[tags.get("restriction") or "(mode-specific or conditional)"] += 1
        relation_keys.update(key for key in tags if key.startswith("restriction:") or key == "except")
        relation_counts["via_way"] += any(m["type"] == "w" and m["role"] == "via" for m in members)
        relation_counts["missing_graph_member"] += any(
            (m["type"] == "w" and m["id"] not in ways)
            or (m["type"] == "n" and m["role"] == "via" and m["id"] not in node_ids) for m in members)
        relation_counts["conditional"] += any(key.startswith("restriction:") and key.endswith(":conditional")
                                              for key in tags)

    directional_keys = tuple(f"{mode}:{direction}" for mode in ("access", "vehicle", "motor_vehicle", "motorcar")
                             for direction in ("forward", "backward")) + ("oneway:vehicle",)
    paths = ", ".join(["%s"] * len(directional_keys))
    db.execute(f"""SELECT osm_way_id, ANY_VALUE(tags) AS tags FROM road_edges WHERE extract_id=%s
                   AND (JSON_SEARCH(JSON_KEYS(tags), 'one', %s) IS NOT NULL
                        OR JSON_CONTAINS_PATH(tags, 'one', {paths})) GROUP BY osm_way_id""",
               (extract, "%:conditional", *(f'$."{key}"' for key in directional_keys)))
    way_keys, conditional_examples = Counter(), {}
    for row in db:
        for key, value in json.loads(row["tags"]).items():
            if key.endswith(":conditional") or key in directional_keys:
                way_keys[key] += 1
                conditional_examples.setdefault(key, value)
    return {"relation_types": dict(relation_types), "relation_keys": dict(relation_keys),
            "relation_counts": dict(relation_counts), "way_keys": dict(way_keys),
            "way_examples": conditional_examples,
            "barriers_on_graph_nodes": dict(Counter(barriers[node] for node in node_ids & barriers.keys()))}


def audit(settings, pbf_dir):
    scopes = json.loads(SCOPE_FILE.read_text())
    catalogue, reports = [], {}
    with transaction(settings) as db:
        for key, scope in scopes.items():
            db.execute("""SELECT x.id, x.source_sha256, x.source_version, x.bounds FROM road_extracts x
                          JOIN cities c ON c.id=x.city_id JOIN states s ON s.code=c.state_code
                          WHERE c.name=%s AND s.code=%s""", (scope["city"], scope["state"]))
            extract = db.fetchone()
            source = pbf_dir / (scope["bbbike"] + ".osm.pbf")
            digest, *expected = BASELINES[key]
            if (not extract or extract["source_sha256"] != digest or file_sha(source) != digest
                    or json.loads(extract["bounds"]) != scope["bounds"]):
                raise ValueError(f"Unexpected extract provenance for {scope['city']}")
            source_bounds, timestamp, places, barriers = inspect_pbf(source, scope)
            if extract["source_version"] != timestamp:
                raise ValueError(f"Stored source version differs from the PBF header for {scope['city']}")
            effective = [fn(a, b) for fn, a, b in zip((max, max, min, min), source_bounds, scope["bounds"])]
            rows = verify_locations(db, extract["id"], scope, effective, places)
            pending = {row["road_node"] for row in rows if row["status"] == "unsupported" and row["road_node"]}
            result = verify(db, extract["id"], candidate_nodes=pending)
            if result.pop("reachable_candidate_nodes", []):
                raise ValueError(f"Unsupported candidate is reachable and requires review for {scope['city']}")
            if [result[field] for field in ("nodes", "directed_edges", "locations", "preserved_restrictions")] != expected:
                raise ValueError(f"Pilot graph or records changed for {scope['city']}")
            if sum(row["status"] != "unsupported" for row in rows) != result["locations"]:
                raise ValueError(f"Catalogue verification missed a saved location in {scope['city']}")
            catalogue.extend(rows)
            reports[key] = {**result, "effective_bounds": effective, "pbf_header_bounds": source_bounds,
                            "catalogue_status": dict(Counter(row["status"] for row in rows))}
            reports[key]["restrictions"] = inspect_restrictions(db, extract["id"], barriers)
    return catalogue, reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf_dir", type=Path)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    catalogue, report = audit(Settings.from_env(), args.pbf_dir)
    with args.catalogue.open("w", encoding="utf-8", newline="") as stream:
        fields = ("state", "city", "name", "source_name", "source_id", "latitude", "longitude", "road_node",
                  "snap_distance_m", "boundary_distance_m", "status", "reason")
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(catalogue, key=lambda row: (row["state"], row["city"], row["name"], row["source_id"])))
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    for scope, result in report.items():
        print(scope, result["catalogue_status"])


if __name__ == "__main__":
    main()
