"""Load approved estimator shards and the frozen MySQL release once per worker."""
from hashlib import sha256
from io import BytesIO
from time import perf_counter

from backend.database.connection import read_snapshot, transaction
from backend.ml.assets import PARAMETERS, pinned_manifest, runtime_versions, verify_files
from backend.ml.history import MySQLHistory, model_version, summarize_mysql
from backend.ml.release import LOOKUP_LEVELS


def load_model(settings, directory, expected_history_digest, timing=None):
    started = perf_counter()
    runtime_versions()
    manifest = pinned_manifest(directory)
    hashes = verify_files(directory, manifest, offline=False)
    verified = perf_counter()
    with transaction(settings) as db:
        read_snapshot(db)
        model_id = model_version(db)
        if model_id is None:
            raise ValueError("Frozen model lookup has not been published")
        installed = summarize_mysql(db, model_id)
        counts = {name: value["rows"] for name, value in installed["levels"].items()}
        if counts != LOOKUP_LEVELS or installed["sha256"] != expected_history_digest:
            raise ValueError("Frozen model lookup did not match the verified source")
    history_verified = perf_counter()
    import joblib
    from backend.ml.inference import RandomForestRelease

    def checked(name):
        data = (directory / name).read_bytes()
        if sha256(data).hexdigest() != hashes[name]:
            raise ValueError(f"Model payload changed after verification: {name}")
        return BytesIO(data)

    bundle = joblib.load(checked("bundle-metadata.joblib"))
    forest = joblib.load(checked("forest-shell.joblib"))
    if forest.estimators_:
        raise ValueError("Unexpected tree payload in the forest shell")
    for name in manifest["estimators"]:
        forest.estimators_.append(joblib.load(checked(name)))
    bundle["random_forest"] = forest
    model = RandomForestRelease(bundle, {name: checked(name) for name in PARAMETERS}, MySQLHistory(settings, model_id))
    if timing is not None:
        timing.update(runtime_artifact_verification_ms=(verified - started) * 1000,
                      mysql_frozen_digest_ms=(history_verified - verified) * 1000,
                      cold_model_initialization_ms=(perf_counter() - started) * 1000)
    return model


def verify_startup(model, startup):
    import numpy as np
    import pandas as pd

    result = model.predict(pd.DataFrame([startup["features"]]))
    expected = startup["expected"]
    if (result.clusters.tolist() != [expected["raw_cluster"]]
            or result.dataset_severity.tolist() != [expected["original_severity"]]
            or model.class_order.tolist() != expected["class_order"]):
        raise ValueError("Startup severity, cluster or class order disagrees with the original fixture")
    target = np.asarray(expected["raw_probabilities"])
    if not np.allclose(result.raw_probabilities[0], target, rtol=0, atol=1e-12):
        raise ValueError("Startup raw probability parity failed")
    return {"cluster": int(result.clusters[0]), "raw_probabilities": result.raw_probabilities[0].tolist(),
            "original_severity": int(result.dataset_severity[0]),
            "max_absolute_probability_difference": float(np.max(np.abs(result.raw_probabilities[0] - target)))}
