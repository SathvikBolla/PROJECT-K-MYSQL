"""Catalogue reads and stored snap evidence."""
import hashlib
import json

from backend.routing.geo import distance
from backend.routing.store import PILOTS


CITY_SQL = """SELECT c.id, c.state_code AS state, c.name, x.id AS extract_id, x.source_sha256,
                     b.extract_id AS enriched FROM cities c
              LEFT JOIN road_extracts x ON x.city_id=c.id
              LEFT JOIN road_barrier_imports b ON b.extract_id=x.id AND b.source_sha256=x.source_sha256"""
LOCATION_SQL = """SELECT l.id, l.name, l.latitude, l.longitude, l.road_node, l.snap_distance_m,
                         l.source_name, l.source_id, l.extract_id, n.latitude AS road_latitude,
                         n.longitude AS road_longitude
                  FROM locations l JOIN road_nodes n ON n.extract_id=l.extract_id AND n.osm_node_id=l.road_node
                  WHERE l.city_id=%s AND l.extract_id=%s AND l.active AND l.snap_distance_m<=100"""


def coverage(city):
    return "partial" if city["enriched"] and (city["state"], city["name"]) in PILOTS else "unavailable"


def signature(row):
    keys = ("id", "latitude", "longitude", "road_node", "snap_distance_m", "source_name",
            "source_id", "extract_id", "road_latitude", "road_longitude")
    return hashlib.sha256(json.dumps([row[k] for k in keys], separators=(",", ":")).encode()).hexdigest()


def pilot_city(db, city_id):
    db.execute(CITY_SQL + " WHERE c.id=%s", (city_id,))
    return db.fetchone()


def eligible(db, city):
    if coverage(city) == "unavailable":
        return []
    db.execute(LOCATION_SQL + " ORDER BY l.name, l.id", (city["id"], city["extract_id"]))
    locations = db.fetchall()
    db.execute("""SELECT v.* FROM routing_location_checks v
                  JOIN locations l ON l.id=v.location_id WHERE l.city_id=%s AND v.graph_sha256=%s""",
               (city["id"], city["source_sha256"]))
    proven = {row["location_id"]: row for row in db}
    result = []
    for location in locations:
        proof = proven.get(location["id"])
        if proof and proof["input_sha256"] == signature(location):
            result.append({**location, "label": f'{location["name"]} · '
                           f'{proof["road_context"] or "unnamed road"}, '
                           f'{location["latitude"]:.5f}, {location["longitude"]:.5f} · #{location["id"]}'})
    return result
