"""Compare frozen MySQL inference to an independently replayed V12 reference."""
import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, precision_recall_fscore_support

from backend.config import Settings
from backend.ml.assets import file_sha
from backend.ml.loader import load_model, verify_startup
from backend.ml.release import CLASS_ORDER, DATASET_LABELS, FEATURE_COUNT, MANIFEST_SHA, REFERENCE_COMMIT, TEST_SHA, VERSION


REFERENCE_MATRIX = [[18035, 2095, 1420], [1715, 2413, 564], [1159, 683, 1916]]
PROBABILITY_TOLERANCE = 1e-12


def metrics(labels, predicted):
    precision, recall, f1, _ = precision_recall_fscore_support(labels, predicted, average="macro", zero_division=0)
    matrix = confusion_matrix(labels, predicted, labels=DATASET_LABELS)
    return {"accuracy": accuracy_score(labels, predicted), "balanced_accuracy": balanced_accuracy_score(labels, predicted),
            "macro_precision": precision, "macro_recall": recall, "macro_f1": f1,
            "original_label_order": list(DATASET_LABELS), "confusion_matrix": matrix.tolist(),
            "s3_recall": matrix[2, 2] / matrix[2].sum()}


def rss_mib():
    try:
        rss = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())])
        return round(int(rss) / 1024, 2)
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


def run(settings, artifacts, test_path, reference, reference_report, history_report):
    frozen = json.loads(reference_report.read_text())
    expected_history = json.loads(history_report.read_text())["fitted_history"]
    if (frozen["reference_basis"] != "independent_pinned_runtime_replay"
            or frozen["reference_commit"] != REFERENCE_COMMIT or frozen["test_ids"] != 30000
            or file_sha(reference) != frozen["reference_sha256"] or file_sha(test_path) != TEST_SHA):
        raise ValueError("Reference evidence is incomplete or disagrees with its frozen identity")
    processing = {}
    base_rss = rss_mib()
    model = load_model(settings, artifacts, expected_history["sha256"], processing)
    model_rss = rss_mib()
    startup = verify_startup(model, frozen["startup"])
    runs = []
    case = pd.DataFrame([frozen["startup"]["features"]])
    for _ in range(15):
        sample = {}
        start = perf_counter()
        model.predict(case, sample)
        sample["warm_prediction_ms"] = (perf_counter() - start) * 1000
        runs.append(sample)

    started = perf_counter()
    with np.load(reference, allow_pickle=False) as archive:
        expected = {name: archive[name] for name in archive.files}
    assert expected["ids"].size == len(set(expected["ids"])) == 30000
    assert expected["columns"].tolist() == model.final_columns and len(model.final_columns) == FEATURE_COUNT
    index, feature_rows, feature_cells, cluster_errors, label_errors, class_errors, source_label_errors = (0,) * 7
    max_probability, sum_probability, outside_tolerance, feature_max = 0., 0., 0, 0.
    compared_ids, labels, predicted = [], [], []
    for test in pd.read_csv(test_path, chunksize=512, float_precision="round_trip"):
        slc = slice(index, index + len(test))
        index += len(test)
        compared_ids.extend(test["ID"])
        transformed, membership = model.transform(test)
        prediction = model.predict_transformed(transformed, membership)
        assert transformed.columns.tolist() == model.final_columns
        row_labels = test["Severity"].to_numpy() + 1
        source_label_errors += np.count_nonzero(expected["labels"][slc] != row_labels)
        labels.extend(row_labels)
        predicted.extend(prediction.dataset_severity)
        observed = transformed.to_numpy(dtype=np.float32)
        values = expected["features"][slc]
        feature_bits_diff = observed.view(np.uint32) != values.view(np.uint32)
        feature_rows += np.count_nonzero(np.any(feature_bits_diff, axis=1))
        feature_cells += np.count_nonzero(feature_bits_diff)
        feature_max = max(feature_max, float(np.max(np.abs(observed - values))))
        cluster_errors += np.count_nonzero(membership != expected["clusters"][slc])
        label_errors += np.count_nonzero(prediction.dataset_severity != expected["predictions"][slc])
        internal = np.array(CLASS_ORDER)[np.argmax(prediction.raw_probabilities * model.multipliers, axis=1)]
        class_errors += np.count_nonzero(internal != expected["predictions"][slc] - 1)
        delta = np.abs(prediction.raw_probabilities - expected["probabilities"][slc])
        max_probability = max(max_probability, float(delta.max()))
        sum_probability += float(delta.sum())
        outside_tolerance += np.count_nonzero(delta > PROBABILITY_TOLERANCE)
    assert len(compared_ids) == 30000
    fields = {"reference_records": len(expected["ids"]),
              "matching_ids": int(np.count_nonzero(expected["ids"] == compared_ids)),
              "missing_ids": len(set(expected["ids"]) - set(compared_ids)),
              "duplicate_ids": len(compared_ids) - len(set(compared_ids)),
              "source_label_mismatches": int(source_label_errors), "feature_columns": FEATURE_COUNT,
              "feature_row_mismatches": int(feature_rows), "feature_value_mismatches": int(feature_cells),
              "max_absolute_feature_difference": feature_max,
              "cluster_mismatches": int(cluster_errors), "original_severity_mismatches": int(label_errors),
              "normalized_severity_mismatches": int(class_errors), "probability_elements": index * 3,
              "max_absolute_probability_difference": max_probability,
              "mean_absolute_probability_difference": sum_probability / (index * 3),
              "probability_values_outside_tolerance": int(outside_tolerance),
              "probability_tolerance": PROBABILITY_TOLERANCE}
    results = metrics(labels, predicted)
    passed = (fields["matching_ids"] == 30000 and not any((feature_rows, feature_cells, cluster_errors, label_errors,
              class_errors, source_label_errors, outside_tolerance, fields["missing_ids"], fields["duplicate_ids"]))
              and results["confusion_matrix"] == REFERENCE_MATRIX)
    report = {"passed": bool(passed), "model_version": VERSION, "manifest_sha256": MANIFEST_SHA,
              "reference": frozen, "startup_mysql": startup, "canonical": fields, "held_out_metrics": results,
              "mysql_fitted_history": expected_history, "platform": platform.platform(),
              "timing": {**processing, **{name: median([item[name] for item in runs]) for name in runs[0]},
                         "mysql_canonical_replay_seconds": round(perf_counter() - started, 3)},
              "process_rss_mib": {"before": base_rss, "after_model": model_rss, "after_canonical": rss_mib()}}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("artifacts", "test-csv", "reference", "reference-report", "history-report", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    report = run(Settings.from_env(), args.artifacts, args.test_csv, args.reference, args.reference_report, args.history_report)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "startup": report["startup_mysql"],
                      "canonical": report["canonical"], "timing": report["timing"]}, indent=2))
    raise SystemExit(0 if report["passed"] else 1)
