"""Optional, fail-closed ML resources with an independent capacity limit."""
from collections import deque
import json
import logging
from math import ceil
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic

from backend.ml.loader import load_model, verify_startup
from backend.ml.release import MANIFEST_SHA, REFERENCE_COMMIT, TEST_SHA, VERSION

ACCEPTANCE = Path(__file__).with_name("parity-acceptance.json")
LOGGER = logging.getLogger("project_k.ml")
PREDICTION_BURST = 32
PREDICTION_WINDOW_SECONDS = 10


def accepted_release():
    receipt = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    if (receipt["version"] != VERSION or receipt["manifest_sha256"] != MANIFEST_SHA
            or receipt["reference_commit"] != REFERENCE_COMMIT or receipt["test_sha256"] != TEST_SHA
            or receipt["canonical_records"] != 30000 or receipt["feature_row_mismatches"] != 0
            or receipt["cluster_mismatches"] != 0 or receipt["prediction_mismatches"] != 0
            or receipt["probability_values_outside_tolerance"] != 0
            or receipt["max_absolute_probability_difference"] > 1e-12):
        raise ValueError("The pinned release has no complete parity evidence")
    return receipt


class InferenceService:
    def __init__(self, settings):
        self.settings = settings
        self.requested = settings.ml_enabled and settings.write_policy.mode != "disabled"
        self.ready_model = None
        self.state = "pending" if self.requested else "disabled"
        self.load_lock = Lock()
        self.capacity = BoundedSemaphore(1)
        self.rate_lock = Lock()
        self.arrivals = deque()

    def prediction_retry_after(self):
        with self.rate_lock:
            now = monotonic()
            while self.arrivals and now - self.arrivals[0] >= PREDICTION_WINDOW_SECONDS:
                self.arrivals.popleft()
            if len(self.arrivals) >= PREDICTION_BURST:
                return max(1, ceil(PREDICTION_WINDOW_SECONDS - (now - self.arrivals[0])))
            self.arrivals.append(now)
            return 0

    def get(self, *, initialize=False):
        if not initialize or self.state != "pending" or not self.load_lock.acquire(blocking=False):
            return self.ready_model
        try:
            if self.state != "pending":
                return self.ready_model
            self.state = "loading"
            receipt = accepted_release()
            if not self.settings.ml_artifacts:
                raise ValueError("The verified artifact directory is required")
            model = load_model(self.settings, Path(self.settings.ml_artifacts), receipt["history_sha256"])
            verify_startup(model, receipt["startup"])
            self.ready_model = model
            self.state = "verified_equivalent"
        except Exception as exc:
            self.state = "verification_failed"
            LOGGER.warning("Model readiness check failed (%s)", type(exc).__name__)
        finally:
            self.load_lock.release()
        return self.ready_model
