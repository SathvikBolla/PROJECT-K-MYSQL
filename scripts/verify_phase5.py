"""Run the final application suite, frozen parity and isolated Docker acceptance."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

INPUTS = ("artifacts", "historical-csv", "historical-snapshot", "road-pbfs", "test-csv",
          "reference", "reference-report", "history-report")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (*INPUTS, "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--verified-deployment-report", type=Path,
                        help="Reuse a completed fresh Docker run rather than reimporting the pinned datasets")
    args = parser.parse_args()
    def options(keys):
        return [part for key in keys for part in ("--" + key, str(getattr(args, key.replace("-", "_")).resolve()))]

    report = args.verified_deployment_report
    if report is not None and not report.is_file():
        parser.error("--verified-deployment-report requires a completed fresh Docker run")
    environment = dict(os.environ, PK_PHASE3_REQUIRED="1", PK_PHASE4_REQUIRED="1")
    subprocess.run([sys.executable, "-m", "scripts.verify_phase4", *options((*INPUTS, "report"))],
                   check=True, env=environment)
    if report is None:
        report = args.report.with_suffix(".deployment.json")
        subprocess.run([sys.executable, "-m", "scripts.verify_deployment", *options(INPUTS[:4]),
                        "--report", str(report.resolve())], check=True, env=environment)
    evidence = json.loads(report.read_text())
    if not (evidence["passed"] and evidence["https_verified"]
            and evidence["demo_record_persisted_with_mysql_and_app_restart"]
            and evidence["db_unavailable_returns_503_and_recovers"]
            and evidence["container_startup_probability_delta"] <= 1e-12):
        raise RuntimeError("Fresh Docker acceptance evidence is incomplete")
    print("Isolated fresh installation and deployment checks passed.")
