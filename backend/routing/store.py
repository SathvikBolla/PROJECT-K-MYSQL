"""Read cached bounded pilot graphs from MySQL."""
from collections import OrderedDict
import json
from threading import Lock

from backend.database.connection import transaction
from backend.routing.engine import Edge, Graph

# Envelopes include the Phase 1 downtown catalogue plus routing margin, inside the extract.
PILOTS = {
    ("CA", "Los Angeles"): ((34.013, -118.292, 34.090, -118.209), "America/Los_Angeles"),
    ("IL", "Chicago"): ((41.839, -87.675, 41.928, -87.594), "America/Chicago"),
    ("CO", "Fort Collins"): ((40.525, -105.117, 40.612, -105.035), "America/Denver"),
}


class GraphStore:
    def __init__(self, settings):
        self.settings = settings
        self.items = OrderedDict()
        self.lock = Lock()

    def get(self, extract_id, digest, envelope):
        key = extract_id, digest, envelope
        with self.lock:
            if key not in self.items:
                if len(self.items) >= 2:
                    self.items.popitem(last=False)
                self.items[key] = load_graph(self.settings, extract_id, digest, envelope)
            self.items.move_to_end(key)
            return self.items[key]


def load_graph(settings, extract, digest, envelope):
    south, west, north, east = envelope
    nodes, edges, tags, barriers = {}, [], {}, {}
    with transaction(settings) as db:
        db.execute("SELECT source_sha256 FROM road_barrier_imports WHERE extract_id=%s", (extract,))
        version = db.fetchone()
        if not version or version["source_sha256"] != digest:
            raise ValueError("Pilot barrier enrichment is unavailable")
        db.execute("""SELECT /*+ MAX_EXECUTION_TIME(10000) */
            a.osm_node_id AS origin, a.latitude AS lat1, a.longitude AS lon1,
            b.osm_node_id AS dest, b.latitude AS lat2, b.longitude AS lon2,
            e.osm_way_id, e.segment_number, e.direction, e.distance_m, e.road_name, e.speed_kph, e.tags
            FROM road_nodes a FORCE INDEX (ix_road_node_geo)
            STRAIGHT_JOIN road_edges e FORCE INDEX (ix_edge_from)
              ON e.extract_id=a.extract_id AND e.from_node=a.osm_node_id
            STRAIGHT_JOIN road_nodes b ON b.extract_id=e.extract_id AND b.osm_node_id=e.to_node
            WHERE a.extract_id=%s AND a.latitude BETWEEN %s AND %s AND a.longitude BETWEEN %s AND %s
              AND b.latitude BETWEEN %s AND %s AND b.longitude BETWEEN %s AND %s
            ORDER BY e.osm_way_id, e.segment_number, e.direction LIMIT 180001""",
                   (extract, south, north, west, east, south, north, west, east))
        if db.rowcount > 180000:
            raise ValueError("Pilot graph exceeds the request capacity")
        for row in db:
            a, b, way = row["origin"], row["dest"], row["osm_way_id"]
            nodes[a] = row["lon1"], row["lat1"]
            nodes[b] = row["lon2"], row["lat2"]
            edges.append(Edge(a, b, way, row["segment_number"], row["direction"], row["distance_m"],
                              row["road_name"], row["speed_kph"]))
            if way not in tags:
                tags[way] = json.loads(row["tags"])
        db.execute("SELECT osm_node_id, tags FROM road_node_barriers WHERE extract_id=%s", (extract,))
        for row in db:
            if row["osm_node_id"] in nodes:
                barriers[row["osm_node_id"]] = json.loads(row["tags"])
        db.execute("SELECT osm_relation_id, members, tags FROM road_restrictions WHERE extract_id=%s", (extract,))
        relations = [(r["osm_relation_id"], json.loads(r["members"]), json.loads(r["tags"])) for r in db]
    return Graph(nodes, edges, tags, barriers, relations)
