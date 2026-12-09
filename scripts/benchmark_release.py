"""Measure mixed read-only traffic against a running protected Project K demo."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import median
import subprocess
from threading import Barrier
from time import perf_counter

import httpx

from backend.config import ROOT, Settings
from backend.database.connection import transaction
from backend.ml.history import LOOKUP, model_version
from backend.routing.evidence import match
from scripts.benchmark_citizen import PAIRS, catalogue


def measure(origin, process_id):
    fixture = json.loads((ROOT / "backend/ml/parity-acceptance.json").read_text())["startup"]["features"]

    def rss():
        if process_id is None:
            return None
        return round(int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(process_id)])) / 1024, 2)

    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=20) as client:
        samples = {"rss_before_mib": rss(), "route": {}}
        cases = []
        for (state, city), pairs in PAIRS.items():
            city_id = next(row["id"] for row in catalogue(client, state) if row["name"] == city)
            places = client.get("/api/v1/catalog/locations", params={"city_id": city_id}).json()["items"]
            ids = {item["name"]: item["id"] for item in places}
            start, end = pairs[0]
            cases.append((city, dict(city_id=city_id, origin_id=ids[start], destination_id=ids[end],
                                     departure="2026-12-09T12:00")))

        def request(method, path, **params):
            start = perf_counter()
            response = client.request(method, "/api/v1" + path, **params)
            response.raise_for_status()
            return round((perf_counter() - start) * 1000, 2), response.json()

        for city, query in cases:
            values = [request("POST", "/routes/compare", json=query) for _ in range(2)]
            assert all(body["status"] == "available" for _, body in values)
            samples["route"][city] = [{"http_ms": elapsed, "server_ms": body["timing_ms"],
                "alternatives": len(body["routes"]), "matched": [r["historical"]["total"] for r in body["routes"]]}
                for elapsed, body in values]
            if city == "Chicago":
                first, second = (r["geometry"]["coordinates"] for r in values[1][1]["routes"])
                middle = first[len(first) // 2]
                outside = next(point for point in second if not match(first,
                    [{"id": 0, "longitude": point[0], "latitude": point[1]}]))
                samples["demonstration_coordinates"] = {"inside_both": middle, "route_two_only": outside}
        samples["router_rss_mib"] = rss()
        cold, status = request("GET", "/ml/model")
        assert status["prediction_ready"]
        samples["model_status_initialization_ms"] = cold
        warm = [request("POST", "/ml/predict", json={"features": fixture}) for _ in range(5)]
        assert all(body["cluster"] == 5 for _, body in warm)
        samples["warm_model_http_ms"] = median(elapsed for elapsed, _ in warm)
        chicago = dict(state="IL", city_id=cases[1][1]["city_id"])
        viewport = dict(chicago, south=41.85, west=-87.69, north=41.94, east=-87.59, zoom=12)
        jobs = {
            "routing": ("POST", "/routes/compare", {"json": cases[1][1]}),
            "prediction": ("POST", "/ml/predict", {"json": {"features": fixture}}),
            "government_summary": ("GET", "/government/severity", {"params": chicago}),
            "government_spatial": ("GET", "/government/spatial", {"params": viewport}),
            "filtered_page": ("GET", "/government/accidents", {"params": dict(chicago, q="Ave", limit=50, offset=250)}),
        }
        mixed = {name: [] for name in jobs}
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            for _ in range(3):
                launch = Barrier(len(jobs))
                def run(job):
                    name, (method, path, payload) = job
                    launch.wait(timeout=5)
                    elapsed, body = request(method, path, **payload)
                    if name == "prediction":
                        assert body["predicted_normalized_severity"] == "S3"
                    if name == "routing":
                        assert body["status"] == "available" and len(body["routes"]) == 2
                    return name, elapsed
                for name, elapsed in pool.map(run, jobs.items()):
                    mixed[name].append(elapsed)
        samples["mixed_http_ms"] = mixed
        samples["mixed_median_http_ms"] = {name: median(values) for name, values in mixed.items()}
        samples["combined_rss_mib"] = rss()
        outcomes = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            for _ in range(3):
                simultaneous = Barrier(2)
                def predict(_):
                    simultaneous.wait(timeout=5)
                    return client.post("/api/v1/ml/predict", json={"features": fixture}).status_code
                outcomes.append(sorted(pool.map(predict, (0, 1))))
        assert [200, 429] in outcomes
        samples["prediction_concurrent_http_statuses"] = outcomes
        sql = {
            "corridor_candidates": ("""SELECT id,latitude,longitude FROM accidents FORCE INDEX (ix_accidents_geo)
                WHERE deleted_at IS NULL AND latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s LIMIT 12001""",
                (41.85, 41.94, -87.69, -87.59)),
            "government_scope": ("""SELECT severity_code,COUNT(*) FROM accidents FORCE INDEX (ix_accidents_scope)
                WHERE state_code=%s AND city_id=%s AND deleted_at IS NULL GROUP BY severity_code""",
                ("IL", chicago["city_id"])),
        }
        with transaction(Settings.from_env()) as db:
            sql["fitted_history"] = (LOOKUP, (json.dumps([["636f7c6f75726179", 1556460000000000]]),
                                            model_version(db), b"City"))
            samples["mysql_query_plans"] = {}
            for name, (query, args) in sql.items():
                db.execute("EXPLAIN " + query, args)
                samples["mysql_query_plans"][name] = [{key: row[key] for key in ("table", "type", "key", "rows", "Extra")}
                                                       for row in db.fetchall()]
        return samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:8019")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    args.report.write_text(json.dumps(measure(args.origin, args.pid), indent=2) + "\n")
