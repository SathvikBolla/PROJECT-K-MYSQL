"""Run regression, operational integrity and full held-out MySQL inference parity."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("artifacts", "historical-csv", "historical-snapshot", "road-pbfs", "test-csv",
                "reference", "reference-report", "history-report", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    environment = dict(os.environ, PK_PHASE3_REQUIRED="1", PK_PHASE4_REQUIRED="1",
                       PK_PHASE4_ARTIFACTS=str(args.artifacts.resolve()))
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        environment.setdefault(key, "1")
    subprocess.run([sys.executable, "-m", "scripts.verify_phase3",
                    "--historical-snapshot", str(args.historical_snapshot), "--historical-csv", str(args.historical_csv),
                    "--road-pbfs", str(args.road_pbfs), "--model-artifacts", str(args.artifacts)],
                   env=environment, check=True)
    subprocess.run([sys.executable, "-m", "scripts.verify_ml_parity",
                    "--artifacts", str(args.artifacts), "--test-csv", str(args.test_csv),
                    "--reference", str(args.reference), "--reference-report", str(args.reference_report),
                    "--history-report", str(args.history_report), "--report", str(args.report)],
                   env=environment, check=True)
