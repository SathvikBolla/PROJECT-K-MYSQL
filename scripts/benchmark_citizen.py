"""Read-only pilot benchmark with directed-edge, geometry and observation checks."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
import resource
import sys
from time import perf_counter
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend.database.connection import transaction
from backend.main import create_app
from backend.routing.catalogue import pilot_city
from backend.routing.engine import Trip
from backend.routing.store import PILOTS

PAIRS = {
    ("CA", "Los Angeles"): [("Pershing Square", "7th Street/Metro Center"), ("Chinatown", "Pershing Square")],
    ("IL", "Chicago"): [("North/Clybourn", "Quincy"), ("Chicago Sports Museum", "Harold Washington Library-State/Van Buren")],
    ("CO", "Fort Collins"): [("Mountain & Howes", "City Park"), ("Avenir Museum", "City Park")],
}


def measured(operation):
    before = perf_counter()
    response = operation()
    response.raise_for_status()
    return response, round((perf_counter() - before) * 1000, 2)


def verify_line(route, graph, trip, envelope):
    points = [tuple(p) for p in route["geometry"]["coordinates"]]
    south, west, north, east = envelope
    assert all(west <= x <= east and south <= y <= north for x, y in points)
    nodes = defaultdict(list)
    for node, point in graph.nodes.items():
        nodes[point].append(node)
    live = {(node, (), 0.0) for node in nodes[points[0]]}
    metres = 0.0
    for a, b in zip(points, points[1:]):
        left, right = math.radians(a[1]), math.radians(b[1])
        dlat = right - left
        dlon = math.radians(b[0] - a[0])
        angle = math.acos(min(1, math.sin(left)*math.sin(right) + math.cos(left)*math.cos(right)*math.cos(dlon)))
        metres += angle * 6371008.8
        next_live = set()
        for node, state, seconds in live:
            for i in graph.out[node]:
                edge = graph.edges[i]
                if graph.nodes[edge.end] == b:
                    continued = trip.advance(state, i)
                    if continued is not None:
                        next_live.add((edge.end, continued, seconds + trip.seconds[i]))
        assert next_live, (a, b)
        live = next_live
    assert abs(metres - route["distance_m"]) <= max(.5, .001 * route["distance_m"])
    assert any(abs(elapsed - route["duration_s"]) <= .051 for _, _, elapsed in live)
    assert route["cumulative_m"][-1] == route["distance_m"]
    return len(points)


def catalogue(client, state):
    cursor = 0
    while cursor is not None:
        payload = client.get("/api/v1/catalog/cities", params={"state": state, "cursor": cursor}).json()
        yield from payload["items"]
        cursor = payload["next_cursor"]


def measure():
    app = create_app()
    output = {}
    with TestClient(app) as client:
        for (state, name), pairs in PAIRS.items():
            city_id = next(row["id"] for row in catalogue(client, state) if row["name"] == name)
            result = client.get("/api/v1/catalog/locations", params={"city_id": city_id}).json()
            locations = {row["name"]: row for row in result["items"]}
            with transaction(app.state.settings) as cursor:
                city = pilot_city(cursor, city_id)
            bounds, zone = PILOTS[state, name]
            output[name] = {"locations": len(result["items"]), "routes": []}
            for pair in pairs:
                for left, right in (pair, tuple(reversed(pair))):
                    departure = "2026-12-09T12:00"
                    payload = {"city_id": city_id, "origin_id": locations[left]["id"],
                               "destination_id": locations[right]["id"], "departure": departure}
                    response, elapsed = measured(lambda: client.post("/api/v1/routes/compare", json=payload))
                    data = response.json()
                    assert data["status"] == "available", (name, left, right, data["status"])
                    graph = app.state.citizen.store.get(city["extract_id"], city["source_sha256"], bounds)
                    trip = Trip(graph, datetime.fromisoformat(departure).replace(tzinfo=ZoneInfo(zone)))
                    summary = []
                    for route in data["routes"]:
                        vertices = verify_line(route, graph, trip, bounds)
                        assert route["geometry"]["coordinates"][0] == [
                            locations[left]["road_longitude"], locations[left]["road_latitude"]]
                        assert route["geometry"]["coordinates"][-1] == [
                            locations[right]["road_longitude"], locations[right]["road_latitude"]]
                        cursor = 0
                        observed, durations = [], []
                        while cursor is not None:
                            r, ms = measured(lambda: client.get(f"/api/v1/routes/{route['id']}/observations",
                                params={"revision": data["dataset_revision"], "limit": 2, "cursor": cursor}))
                            page = r.json()
                            observed.extend(page["items"])
                            durations.append(ms)
                            cursor = page["next_cursor"]
                        evidence = route["historical"]
                        assert len({row["id"] for row in observed}) == evidence["total"] == len(observed)
                        totals = Counter(row["severity"] for row in observed)
                        assert all(totals[k] == v for k, v in evidence["counts"].items())
                        assert all(row["distance_m"] <= 50 for row in observed)
                        summary.append({"distance_m": route["distance_m"], "duration_s": route["duration_s"],
                                        "matched": evidence["total"], "counts": evidence["counts"],
                                        "percentages": evidence["percentages"], "vertices": vertices,
                                        "observation_page_ms": durations})
                    output[name]["routes"].append({"pickup": left, "destination": right, "elapsed_ms": elapsed,
                                                    "server_ms": data["timing_ms"], "alternatives": summary})
            south, west, north, east = bounds
            roads, elapsed = measured(lambda: client.get("/api/v1/map/roads", params={"city_id": city_id,
                "south": south, "west": west, "north": north, "east": east, "detail": 1}))
            output[name]["basemap"] = {"bytes": len(roads.content), "ms": elapsed, "edges": len(roads.json()["items"]),
                                      "truncated": roads.json()["truncated"]}
            print(name, "four directions verified", flush=True)
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    output["peak_rss_mib"] = round(raw / (1024**2 if sys.platform == "darwin" else 1024), 2)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(measure(), indent=2) + "\n")
