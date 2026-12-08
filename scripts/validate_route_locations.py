"""Verify the Phase 1 provisional candidates against actual maneuver-constrained paths."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from backend.config import ROOT
from backend.database.connection import migration_settings, transaction
from backend.routing.catalogue import CITY_SQL, LOCATION_SQL, signature
from backend.routing.engine import RoutingLimit, Trip, shortest
from backend.routing.store import PILOTS, load_graph


def reachable(trip, a, b):
    if a == b or a not in trip.graph.nodes or b not in trip.graph.nodes:
        return False
    try:
        forward = shortest(trip, a, b, monotonic() + 1.5, maximum=38_000)
        return bool(forward and shortest(trip, b, a, monotonic() + 1.5, maximum=38_000))
    except RoutingLimit:
        return False


def audit(settings, reference, *, save):
    with reference.open(encoding="utf-8") as file:
        candidates = {(r["state"], r["city"], r["source_id"]): r for r in csv.DictReader(file)
                      if r["status"] == "recommended"}
    report = {}
    for (state, name), (envelope, tz) in PILOTS.items():
        with transaction(settings) as db:
            db.execute(CITY_SQL + " WHERE c.state_code=%s AND c.name=%s", (state, name))
            city = db.fetchone()
            db.execute(LOCATION_SQL, (city["id"], city["extract_id"]))
            locations = db.fetchall()
        expected = {key[2]: value for key, value in candidates.items() if key[:2] == (state, name)}
        rows = [row for row in locations if row["source_id"] in expected]
        if len(rows) != len(expected):
            raise ValueError(f"{name}: a pinned candidate is missing")
        for row in rows:
            src = expected[row["source_id"]]
            if (row["source_name"] != "OpenStreetMap" or row["road_node"] != int(src["road_node"])
                    or (row["latitude"], row["longitude"]) != (float(src["latitude"]), float(src["longitude"]))):
                raise ValueError(f"{name}: candidate identity or coordinates differ")
        start = monotonic()
        graph = load_graph(settings, city["extract_id"], city["source_sha256"], envelope)
        cold = monotonic() - start
        departure = datetime(2026, 12, 9, 12, tzinfo=ZoneInfo(tz))
        trip = Trip(graph, departure)
        ordered = sorted(rows, key=lambda r: (r["snap_distance_m"], r["id"]))
        validated = []
        anchor = None
        start = monotonic()
        for candidate in ordered[:5]:
            reachable_rows = [row for row in ordered if reachable(trip, candidate["road_node"], row["road_node"])]
            if len(reachable_rows) > len(validated):
                anchor, validated = candidate, reachable_rows
            if anchor and len(validated) >= len(rows) - sum(r["road_node"] == anchor["road_node"] for r in rows):
                break
        if anchor:
            validated.extend(r for r in rows if r["road_node"] == anchor["road_node"])
        accepted_ids = {row["id"] for row in validated}
        report[name] = {"candidates": len(rows), "validated": len(validated), "anchor": anchor["name"] if anchor else None,
                        "withheld": [row["name"] for row in rows if row["id"] not in accepted_ids],
                        "cold_seconds": round(cold, 3), "validation_seconds": round(monotonic() - start, 3),
                        "graph_edges": len(graph.edges), "graph_nodes": len(graph.nodes),
                        "locally_incomplete_relations": graph.incomplete}
        if save and validated:
            records = []
            for row in validated:
                streets = sorted({graph.edges[i].name for i in graph.out[row["road_node"]]
                                  if trip.seconds[i] and graph.edges[i].name})
                other = next(r for r in validated if r["road_node"] != row["road_node"])
                proof = anchor if row["road_node"] != anchor["road_node"] else other
                records.append((row["id"], signature(row), city["source_sha256"], proof["id"],
                                streets[0] if streets else None, departure.astimezone(timezone.utc).replace(tzinfo=None)))
            with transaction(settings) as db:
                db.execute("""DELETE v FROM routing_location_checks v JOIN locations l ON l.id=v.location_id
                              WHERE l.city_id=%s""", (city["id"],))
                db.executemany("INSERT INTO routing_location_checks VALUES (%s,%s,%s,%s,%s,%s)", records)
        print(name, report[name], flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    data = audit(migration_settings(), ROOT / "docs/PROVISIONAL_LOCATION_CATALOGUE.csv", save=args.save)
    args.report.write_text(json.dumps(data, indent=2) + "\n")
