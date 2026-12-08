"""Import ODbL OpenStreetMap geometry from a bounded BBBike PBF extract."""
import argparse
from collections import Counter, defaultdict
from itertools import islice
import json
from math import asin, cos, floor, radians, sin, sqrt
from pathlib import Path
import re

from backend.config import ROOT
from backend.database.connection import migration_settings, transaction
from scripts.import_history import coordinates, file_sha

SCOPE_FILE = ROOT / "data/road-scopes.json"
HIGHWAYS = frozenset("""motorway motorway_link trunk trunk_link primary primary_link secondary secondary_link
tertiary tertiary_link unclassified residential living_street service""".split())
LOCAL_HIGHWAYS = ("residential", "living_street", "tertiary", "unclassified", "secondary", "primary")
ACCESS_DENY = {"no", "private", "customers", "delivery", "destination", "agricultural", "forestry", "permit"}


def distance_m(a, b):
    lat_a, lon_a = map(radians, a)
    lat_b, lon_b = map(radians, b)
    term = sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
    return 12_742_017.6 * asin(sqrt(min(1.0, term)))


def inside(coord, bounds):
    lat, lon = coord
    south, west, north, east = bounds
    return south <= lat <= north and west <= lon <= east


def permitted(tags):
    if tags.get("highway") not in HIGHWAYS or tags.get("area") == "yes":
        return False
    restriction = next((tags[k] for k in ("motorcar", "motor_vehicle", "vehicle", "access") if k in tags), "")
    return restriction not in ACCESS_DENY and tags.get("service") not in {"driveway", "parking_aisle", "emergency_access"}


def directions(tags):
    value = tags.get("oneway:motorcar", tags.get("oneway:motor_vehicle", tags.get("oneway", "")))
    if value in {"yes", "1", "true"}:
        return (1,)
    if value == "-1":
        return (-1,)
    if value in {"no", "0", "false"}:
        return (1, -1)
    if value:
        return ()
    if tags.get("junction") in {"roundabout", "circular"} or tags["highway"] == "motorway":
        return (1,)
    return (1, -1)


def speed(tags, direction):
    key = "maxspeed:forward" if direction == 1 else "maxspeed:backward"
    value = tags.get(key, tags.get("maxspeed", ""))
    result = re.fullmatch(r"([1-9][0-9]{0,2})(?:\s*(mph|km/h|kph))?", value.strip())
    if not result:
        return None
    return int(result[1]) * (1.609344 if result[2] == "mph" else 1)


def public_place(tags):
    name = tags.get("name", "").strip()
    if not name or name == tags.get("brand") or tags.get("access") in {"no", "private"}:
        return False
    return (tags.get("amenity") in {"library", "bus_station", "community_centre", "university"}
            or tags.get("railway") == "station" or tags.get("tourism") == "museum")


def collect(path, config):
    import osmium

    nodes, edges, places, restrictions, way_ids, local = {}, [], [], [], set(), set()
    bounds = config["bounds"]
    excluded = Counter()

    def coord(location):
        return coordinates(location.lat, location.lon) if location.valid() else None

    class Handler(osmium.SimpleHandler):
        def node(self, node):
            position = coord(node.location)
            if position and inside(position, config["catalogue_bounds"]) and public_place(node.tags):
                places.append((node.id, node.tags["name"].strip(), position))

        def way(self, way):
            if not permitted(way.tags):
                return
            tags = dict(way.tags)
            permitted_directions = directions(tags)
            if not permitted_directions:
                excluded["unsupported_oneway"] += 1
                return
            points = [(node.ref, coord(node.location)) for node in way.nodes]
            tag_json = json.dumps(tags, ensure_ascii=False)
            for index, ((a, point_a), (b, point_b)) in enumerate(zip(points, points[1:])):
                if not point_a or not point_b or not inside(point_a, bounds) or not inside(point_b, bounds):
                    continue
                length = distance_m(point_a, point_b)
                if a == b or length <= 0:
                    excluded["zero_length_segments"] += 1
                    continue
                nodes[a], nodes[b] = point_a, point_b
                way_ids.add(way.id)
                if tags["highway"] in LOCAL_HIGHWAYS:
                    local.update((a, b))
                for direction in permitted_directions:
                    origin, end = (a, b) if direction == 1 else (b, a)
                    edges.append((way.id, index, direction, origin, end, length, tags.get("name"),
                                  speed(tags, direction), "two_way" if len(permitted_directions) == 2 else "one_way",
                                  tag_json))

        def relation(self, relation):
            tags = dict(relation.tags)
            if tags.get("type") != "restriction":
                return
            members = [{"type": member.type, "id": member.ref, "role": member.role} for member in relation.members]
            if any(member["type"] == "w" and member["id"] in way_ids for member in members):
                restrictions.append((relation.id, json.dumps(members), json.dumps(tags, ensure_ascii=False)))

    reader = osmium.io.Reader(str(path))
    header = reader.header()
    timestamp = header.get("osmosis_replication_timestamp")
    reader.close()
    Handler().apply_file(str(path), locations=True, idx="flex_mem")
    return nodes, edges, places, restrictions, local, excluded, timestamp


def reachable(graph, origin):
    stack, seen = [origin], {origin}
    while stack:
        for neighbor in graph.get(stack.pop(), ()):
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return seen


def snapping(nodes, local, places):
    def cell(point):
        return tuple(floor(value * 400) for value in point)

    buckets = defaultdict(list)
    for node in local:
        buckets[cell(nodes[node])].append(node)
    found = []
    unavailable = []
    for source_id, name, point in sorted(places, key=lambda item: item[0]):
        x, y = cell(point)
        candidates = (node for i in range(x - 1, x + 2) for j in range(y - 1, y + 2)
                      for node in buckets.get((i, j), ()))
        length, road = min(((distance_m(nodes[node], point), node) for node in candidates),
                           default=(float("inf"), None))
        if length <= 150:
            found.append((source_id, name, *point, road, length))
        else:
            unavailable.append({"osm_node": source_id, "name": name, "reason": "no eligible road node within 150 m"})
    return found, unavailable


def connect_locations(nodes, edges, places, local):
    forward, reverse = graphs((edge[3], edge[4]) for edge in edges)
    found, unavailable = snapping(nodes, local, places)
    for start in found:
        mutual = reachable(forward, start[4]) & reachable(reverse, start[4])
        active = [candidate for candidate in found if candidate[4] in mutual]
        if len({candidate[4] for candidate in active}) >= 2:
            return active, unavailable + [
                {"osm_node": item[0], "name": item[1], "reason": "outside selected mutually reachable component"}
                for item in found if item[4] not in mutual
            ]
    raise ValueError("No mutually accessible distinct named locations in this extract")


def graphs(pairs):
    forward, reverse = defaultdict(list), defaultdict(list)
    for a, b in pairs:
        forward[a].append(b)
        reverse[b].append(a)
    return forward, reverse


def batches(items, size=500):
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


def edges_to_db(db, extract, nodes, edges):
    for batch in batches(edges):
        rows = []
        for edge in batch:
            start, end = (nodes[edge[3]], nodes[edge[4]])
            wkt = f"LINESTRING({start[1]} {start[0]},{end[1]} {end[0]})"
            rows.append((extract, *edge, wkt))
        placeholders = ",".join(["(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_GeomFromText(%s))"] * len(rows))
        db.execute("""INSERT INTO road_edges (extract_id,osm_way_id,segment_number,direction,
            from_node,to_node,distance_m,road_name,speed_kph,direction_restriction,tags,geometry) VALUES """
                   + placeholders, tuple(value for row in rows for value in row))


def verify(db, extract, *, candidate_nodes=()):
    db.execute("SELECT COUNT(*) AS n FROM road_nodes WHERE extract_id=%s", (extract,))
    nodes = db.fetchone()["n"]
    db.execute("""SELECT COUNT(*) AS n, SUM(speed_kph IS NOT NULL) AS speed_count,
                  SUM(direction_restriction='one_way') AS one_way,
                  SUM(ST_NumPoints(geometry)<>2 OR NOT ST_IsValid(geometry)
                      OR ST_X(ST_StartPoint(geometry))<>a.longitude OR ST_Y(ST_StartPoint(geometry))<>a.latitude
                      OR ST_X(ST_EndPoint(geometry))<>b.longitude OR ST_Y(ST_EndPoint(geometry))<>b.latitude) AS invalid
                  FROM road_edges e
                  JOIN road_nodes a ON a.extract_id=e.extract_id AND a.osm_node_id=e.from_node
                  JOIN road_nodes b ON b.extract_id=e.extract_id AND b.osm_node_id=e.to_node
                  WHERE e.extract_id=%s""", (extract,))
    edge_counts = db.fetchone()
    if not edge_counts["n"] or edge_counts["invalid"]:
        raise ValueError("Missing or mismatched persisted road geometries")
    db.execute("SELECT from_node, to_node FROM road_edges WHERE extract_id=%s", (extract,))
    graph, reverse = graphs((row["from_node"], row["to_node"]) for row in db)
    db.execute("""SELECT l.source_id, l.name, l.road_node, l.snap_distance_m, l.latitude, l.longitude
                  FROM locations l JOIN road_extracts x ON x.id=l.extract_id AND x.city_id=l.city_id
                  WHERE l.extract_id=%s AND l.active ORDER BY l.source_id""", (extract,))
    locations = db.fetchall()
    if len({item["road_node"] for item in locations}) < 2:
        raise ValueError("Distinct active road-linked places required")
    origin = locations[0]
    destination = next(item for item in locations if item["road_node"] != origin["road_node"])
    forward = reachable(graph, origin["road_node"])
    mutual = forward & reachable(reverse, origin["road_node"])
    if any(item["road_node"] not in mutual or not 0 <= item["snap_distance_m"] <= 150 for item in locations):
        raise ValueError("Persisted location accessibility failed")
    db.execute("SELECT COUNT(*) AS n FROM road_restrictions WHERE extract_id=%s", (extract,))
    restrictions = db.fetchone()["n"]
    result = {"nodes": nodes, "directed_edges": edge_counts["n"], "one_way_edges": int(edge_counts["one_way"]),
            "edges_with_speed": int(edge_counts["speed_count"]), "preserved_restrictions": restrictions,
            "verified_location_component_nodes": len(mutual), "locations": len(locations),
            "bidirectionally_reachable_example": [origin["name"], destination["name"]],
            "min_snap_m": round(min(item["snap_distance_m"] for item in locations), 2),
            "max_snap_m": round(max(item["snap_distance_m"] for item in locations), 2)}
    if candidate_nodes:
        result["reachable_candidate_nodes"] = sorted(mutual.intersection(candidate_nodes))
    return result


def import_scope(settings, path, config, expected_sha):
    checksum = file_sha(path)
    if checksum != expected_sha:
        raise ValueError("Road extract SHA-256 did not match")
    with transaction(settings) as db:
        lock = f'{settings.database}:roads:{config["city"]}'
        db.execute("SELECT GET_LOCK(%s, 15) AS acquired", (lock,))
        if db.fetchone()["acquired"] != 1:
            raise RuntimeError("Could not lock the road extract")
        db.execute("SELECT id FROM cities WHERE name=%s AND state_code=%s", (config["city"], config["state"]))
        city = db.fetchone()
        if not city:
            raise ValueError("Import the verified historical scope before importing its roads")
        db.execute("SELECT id, source_sha256, source_version, bounds FROM road_extracts WHERE city_id=%s", (city["id"],))
        row = db.fetchone()
        details = {}
        if row:
            if row["source_sha256"] != checksum or json.loads(row["bounds"]) != config["bounds"]:
                raise ValueError("An earlier road extract exists. A reviewed dataset update is required.")
            extract, version = row["id"], row["source_version"]
        else:
            nodes, edges, places, restrictions, local, excluded, version = collect(path, config)
            version = version or "bbbike-sha256:" + checksum
            active, unavailable = connect_locations(nodes, edges, places, local)
            db.execute("""INSERT INTO road_extracts (city_id, source_sha256, source_version, bounds, verified_at)
                          VALUES (%s,%s,%s,%s,UTC_TIMESTAMP(6))""",
                       (city["id"], checksum, version, json.dumps(config["bounds"])))
            extract = db.lastrowid
            for batch in batches((extract, node, *point) for node, point in nodes.items()):
                db.executemany("INSERT INTO road_nodes (extract_id,osm_node_id,latitude,longitude) VALUES (%s,%s,%s,%s)", batch)
            edges_to_db(db, extract, nodes, edges)
            for batch in batches((extract, *restriction) for restriction in restrictions):
                db.executemany("INSERT INTO road_restrictions (extract_id,osm_relation_id,members,tags) VALUES (%s,%s,%s,%s)", batch)
            db.executemany("""INSERT INTO locations (city_id, name, latitude, longitude, source_name, source_id,
                              extract_id, road_node, snap_distance_m) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                           [(city["id"], name, lat, lon, "OpenStreetMap", f"node/{key}", extract, node, length)
                            for key, name, lat, lon, node, length in active])
            details = {"unavailable_candidates": unavailable, "excluded": excluded}
            del nodes, edges, places, restrictions, local
        result = verify(db, extract)
    return {"state": config["state"], "city": config["city"], "bounds": config["bounds"],
            "catalogue_bounds": config["catalogue_bounds"], "source_sha256": checksum, "source_version": version,
            "existing": bool(row), **result, **details}


def main():
    scopes = json.loads(SCOPE_FILE.read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=scopes)
    parser.add_argument("pbf", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    result = import_scope(migration_settings(), args.pbf, scopes[args.scope], args.sha256.lower())
    output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    args.report.write_text(output)
    print(output)


if __name__ == "__main__":
    main()
