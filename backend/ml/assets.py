"""Hash verification for the trusted V12 release before joblib deserialization."""
from hashlib import sha256
from importlib.metadata import version
import json

from backend.ml.release import BUNDLE_SHA, DEPENDENCIES, MANIFEST_NAME, MANIFEST_SHA, NAME

MODEL_PAYLOADS = ("bundle-metadata.joblib", "forest-shell.joblib")
PARAMETERS = ("Project_K_Numerical_Parameters.csv", "Project_K_Boolean_Parameters.csv",
              "Project_K_Category_Vocabulary.csv", "Project_K_Feature_Columns.csv")


def file_sha(path):
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pinned_manifest(directory):
    contents = (directory / MANIFEST_NAME).read_bytes()
    if sha256(contents).hexdigest() != MANIFEST_SHA:
        raise ValueError("Model manifest digest differs from the pinned release")
    manifest = json.loads(contents)
    names = [f"trees/{index:03}.joblib" for index in range(120)]
    if (manifest["format"] != 1 or manifest["fitted_model"] != NAME or manifest["estimators"] != names
            or manifest["source_model_files"]["Project_K_RF_KMeans_Final_Bundle.joblib"] != BUNDLE_SHA
            or len(manifest["files"]) != 123 or not {*names, *MODEL_PAYLOADS} <= manifest["files"].keys()):
        raise ValueError("Unexpected model provenance or estimator inventory")
    return manifest


def payloads(manifest, *, offline):
    needed = manifest["files"] if offline else (*MODEL_PAYLOADS, *manifest["estimators"])
    files = {name: manifest["files"][name]["sha256"] for name in needed}
    files.update({name: manifest["source_model_files"][name] for name in PARAMETERS})
    return files


def verify_files(directory, manifest, *, offline):
    expected = payloads(manifest, offline=offline)
    for name, digest in expected.items():
        if file_sha(directory / name) != digest:
            raise ValueError(f"Model payload digest mismatch for {name}")
    return expected


def runtime_versions():
    versions = {name: version(name) for name in DEPENDENCIES}
    if versions != DEPENDENCIES:
        raise ValueError("Installed ML versions differ from the pinned release")
    return versions
