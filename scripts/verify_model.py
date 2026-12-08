"""Verify V12 model artifacts and frozen lookup schema without loading the estimators."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from backend.ml.release import MANIFEST_NAME, MANIFEST_SHA, NAME, VERSION
from scripts.import_history import file_sha


def verify_assets(directory):
    path = directory / MANIFEST_NAME
    if file_sha(path) != MANIFEST_SHA:
        raise ValueError("V12 model manifest digest differs from the pinned release")
    manifest = json.loads(path.read_text())
    if manifest["fitted_model"] != NAME or len(manifest["estimators"]) != 120:
        raise ValueError("Unexpected model or estimator count")
    assets = {name: item["sha256"] for name, item in manifest["files"].items()}
    assets.update({name: digest for name, digest in manifest["source_model_files"].items() if name.endswith(".csv")})
    invalid = [name for name, expected in assets.items()
               if not (directory / name).is_file() or file_sha(directory / name) != expected]
    if invalid:
        raise ValueError(f"Missing or changed model assets: {', '.join(invalid)}")
    history = directory / "fitted-history.sqlite3"
    with closing(sqlite3.connect(history.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        fields = [row[1] for row in db.execute("PRAGMA table_info(history)")]
        if fields != ["level", "key", "available", "count", "total", "high_count", "ordinal"]:
            raise ValueError("Unexpected fitted lookup schema")
        levels = dict(db.execute("SELECT level, COUNT(*) FROM history GROUP BY level"))
    return {"model": NAME, "version": VERSION, "manifest_sha256": MANIFEST_SHA,
            "verified_payloads": len(assets), "estimators": 120,
            "frozen_lookup_rows": sum(levels.values()), "levels": levels}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_assets(args.artifacts), indent=2))
