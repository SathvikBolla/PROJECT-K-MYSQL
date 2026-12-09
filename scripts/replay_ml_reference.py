"""Run the original pinned V12 code in an isolated interpreter and freeze its output."""
import argparse
import csv
from hashlib import file_digest, sha256
from importlib.metadata import version
import json
from pathlib import Path
import sqlite3
from contextlib import closing
import subprocess
import sys
from time import perf_counter

from backend.ml.assets import file_sha, pinned_manifest, verify_files
from backend.ml.release import ARCHIVED_REFERENCE_SHA, DEPENDENCIES, REFERENCE_COMMIT, TEST_SHA

CSV_SHA = "dd6754879e389a6e4510b7dd2ac07c4c238a834bed16cade6f7963a80bcd77ef"
SNAPSHOT_SHA = "dc6e5f6a573b40a918bce1e354e0b5fa59d8ad6dd4bcbdebdd04c78ed9fbea0d"

REFERENCE_FILES = {
    "backend/inference.py": "0bef891ae1884f6887817ceaf4c1e8f3cce1e56dd93f1628f082bd65c2d6f692",
    "backend/model_storage.py": "cb08924946836c4d72a80779eda0fa99215aece3cf37492be6f8eec84beeb7e7",
    "backend/release.py": "514b6e51021a14cdb926039e7bea599eb262330a71c932c9e3a7d7ff54155b0d",
    "backend/b8_model_pin.py": "52fee7eb99dfea1396e0442bd2432dbf756e40aa75a8b1608c46507d4f84c547",
    "contracts/openapi.shared.proposed.yaml": "605a4fc8036f256ceb630fba6603e1ac8786473a3772a8a4aa07454b210096c8",
    "contracts/openapi.v12.yaml": "67896b9f59cf144808823191376d096948f95c30f58d28fae11a7fb222b6eace",
    "data/startup-parity.json": "d4163118e452cc3ea2fc021fe632feedeac1a273105260d3fea2af8b3262f856",
}

# The child imports only the original V12 package from the verified archive.
REPLAY = r"""
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
import pandas as pd

root, artifacts, test_path, output = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from backend.inference import RandomForestRelease
from backend.release import CONTRACT

started = perf_counter()
model = RandomForestRelease(artifacts)
assert model.class_order.tolist() == [1, 2, 3]
assert model.multipliers.tolist() == [1., 1.25, 1.25]
expected = json.loads((root / "data/startup-parity.json").read_text())
operation = CONTRACT["paths"]["/ml/predict/raw"]["post"]
fixture = operation["requestBody"]["content"]["application/json"]["examples"]["rfReference"]["value"]["features"]
expected_label = operation["responses"]["200"]["content"]["application/json"]["example"]["predicted_severity"]
startup = model.predict(pd.DataFrame([fixture]))
assert startup.clusters.tolist() == [expected["raw_cluster"]]
assert startup.dataset_severity.tolist() == [expected_label]
np.testing.assert_allclose(startup.raw_probabilities[0], expected["raw_probabilities"], rtol=0, atol=1e-12)
fixtures = {"features": fixture, "expected": {**expected, "original_severity": expected_label},
            "source_contract_sha256": "605a4fc8036f256ceb630fba6603e1ac8786473a3772a8a4aa07454b210096c8"}
result = {"startup_cluster": int(startup.clusters[0]),
          "startup_max_probability_delta": float(np.max(np.abs(startup.raw_probabilities[0] - expected["raw_probabilities"]))),
          "original_model_and_startup_seconds": round(perf_counter() - started, 3)}
run = perf_counter()
features, clusters, raw, predictions, ids, labels = [], [], [], [], [], []
for test in pd.read_csv(test_path, chunksize=512, float_precision="round_trip"):
    transformed, membership = model.transform(test)
    prediction = model.predict_transformed(transformed, membership)
    features.append(transformed.to_numpy(dtype=np.float32))
    clusters.append(membership)
    raw.append(prediction.raw_probabilities)
    predictions.append(prediction.dataset_severity)
    ids.extend(test["ID"])
    labels.extend(test["Severity"] + 1)
assert len(ids) == len(set(ids)) == 30000
with output.open("xb") as stream:
    np.savez_compressed(stream, ids=np.array(ids), labels=np.array(labels), columns=np.array(model.final_columns),
                        features=np.concatenate(features), clusters=np.concatenate(clusters),
                        probabilities=np.concatenate(raw), predictions=np.concatenate(predictions))
result["original_canonical_replay_seconds"] = round(perf_counter() - run, 3)
print(json.dumps({"measurements": result, "startup": fixtures}))
"""


def check_inputs(source_csv, test_csv, snapshot):
    paths = ((source_csv, CSV_SHA), (test_csv, TEST_SHA), (snapshot, SNAPSHOT_SHA))
    for path, digest in paths:
        if file_sha(path) != digest:
            raise ValueError(f"Unverified canonical input: {path.name}")
    with test_csv.open(encoding="utf-8-sig", newline="") as rows:
        reader = csv.DictReader(rows)
        test_columns = reader.fieldnames
        test = {row["ID"]: row for row in reader}
    if len(test) != 30000:
        raise ValueError("Unexpected canonical test IDs")
    with closing(sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        split = dict(db.execute("SELECT record_id, recorded_severity FROM records WHERE record_split='test'"))
    if len(split) != 30000 or any(split.get(key) != int(row["Severity"]) + 1 for key, row in test.items()):
        raise ValueError("Canonical test IDs or labels disagree with the pinned split")
    source_test = {}
    with source_csv.open(encoding="utf-8-sig", newline="") as rows:
        reader = csv.DictReader(rows)
        common = list(set(test_columns) & set(reader.fieldnames))
        for row in reader:
            if row["ID"] in test:
                source_test[row["ID"]] = row
    if len(source_test) != 30000:
        raise ValueError("Canonical test ID missing in source CSV")
    # The separately exported canonical test CSV may round decimal text or change
    # missing-value spelling. Its byte pin establishes order and input values.
    exact_common = sum(all(row[k] == source_test[key][k] for k in common) for key, row in test.items())
    return {"test_ids": len(test), "snapshot_split_labels_matched": len(split),
            "source_record_ids_matched": len(source_test), "exact_source_csv_text_rows": exact_common,
            "ordered_ids_sha256": sha256(("\n".join(test) + "\n").encode()).hexdigest(),
            "test_sha256": TEST_SHA, "snapshot_sha256": SNAPSHOT_SHA, "source_csv_sha256": CSV_SHA}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("reference", "artifacts", "source-csv", "test-csv", "snapshot", "output", "summary"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    inputs = check_inputs(args.source_csv, args.test_csv, args.snapshot)
    for name, digest in REFERENCE_FILES.items():
        if file_sha(args.reference / name) != digest:
            raise ValueError(f"Wrong reference source: {name}")
    if {name: version(name) for name in DEPENDENCIES} != DEPENDENCIES:
        raise ValueError("The original runtime needs the pinned ML dependency versions")
    assets = verify_files(args.artifacts, pinned_manifest(args.artifacts), offline=True)
    command = [sys.executable, "-I", "-c", REPLAY,
               *map(lambda p: str(p.resolve()), (args.reference, args.artifacts, args.test_csv, args.output))]
    original = json.loads(subprocess.check_output(command, cwd=args.reference))
    args.output.chmod(0o444)
    with args.output.open("rb") as stream:
        reference_digest = file_digest(stream, "sha256").hexdigest()
    report = {**original, **inputs, "reference_basis": "independent_pinned_runtime_replay",
              "reference_commit": REFERENCE_COMMIT, "expected_archived_npz_sha256": ARCHIVED_REFERENCE_SHA,
              "implementation_sha256": REFERENCE_FILES, "fitted_history_source_sha256": assets["fitted-history.sqlite3"],
              "verified_payloads": len(assets), "runtime": sys.version.split()[0], "dependencies": DEPENDENCIES,
              "reference_sha256": reference_digest}
    args.summary.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({**report["measurements"], "test_ids": report["test_ids"],
                      "reference_sha256": reference_digest}, indent=2))


if __name__ == "__main__":
    main()
