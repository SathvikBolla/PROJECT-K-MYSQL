"""Enrich existing graph nodes from the three retained, hash-pinned OSM extracts."""
import argparse
import json
from pathlib import Path

import osmium

from backend.database.connection import migration_settings, transaction
from scripts.import_history import file_sha
from scripts.import_roads import SCOPE_FILE, batches
from scripts.verify_catalogue import BASELINES


def enrich(db, directory):
    for key, scope in json.loads(SCOPE_FILE.read_text()).items():
        expected, *_ = BASELINES[key]
        path = directory / (scope["bbbike"] + ".osm.pbf")
        if file_sha(path) != expected:
            raise ValueError(f"Unexpected PBF digest for {scope['city']}")
        db.execute("SELECT id FROM road_extracts WHERE source_sha256=%s FOR UPDATE", (expected,))
        extract = db.fetchone()
        if not extract:
            raise ValueError(f"Missing installed extract for {scope['city']}")
        extract_id = extract["id"]
        db.execute("SELECT source_sha256, barrier_count FROM road_barrier_imports WHERE extract_id=%s", (extract_id,))
        prior = db.fetchone()
        if prior:
            db.execute("SELECT COUNT(*) AS n FROM road_node_barriers WHERE extract_id=%s", (extract_id,))
            if prior["source_sha256"] != expected or prior["barrier_count"] != db.fetchone()["n"]:
                raise ValueError(f"Inconsistent enriched state for {scope['city']}")
            print(f"{scope['city']}: {prior['barrier_count']} barriers already verified")
            continue
        candidates = {node.id: json.dumps(dict(node.tags), ensure_ascii=False)
                      for node in osmium.FileProcessor(str(path), osmium.osm.NODE)
                      .with_filter(osmium.filter.KeyFilter("barrier"))}
        count = 0
        for batch in batches(candidates):
            db.execute("SELECT osm_node_id FROM road_nodes WHERE extract_id=%s AND osm_node_id IN %s",
                       (extract_id, batch))
            rows = [(extract_id, row["osm_node_id"], candidates[row["osm_node_id"]]) for row in db]
            if rows:
                count += db.executemany("INSERT INTO road_node_barriers VALUES (%s,%s,%s)", rows)
        db.execute("INSERT INTO road_barrier_imports VALUES (%s,%s,%s)", (extract_id, expected, count))
        print(f"{scope['city']}: enriched {count} graph nodes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf_dir", type=Path)
    args = parser.parse_args()
    with transaction(migration_settings()) as cursor:
        enrich(cursor, args.pbf_dir)
