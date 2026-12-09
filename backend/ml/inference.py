"""V12 frozen transform and weighted inference, adapted to an injected MySQL history.

Numerical routines from PROJECT-K-PS17 commit 7da20300084abb81b534f6ff55b0c63057f9603f.
"""

from dataclasses import dataclass
from time import perf_counter

import numpy as np
import pandas as pd

from .release import CLASS_ORDER, DATASET_LABELS, DECISION_MULTIPLIERS, FEATURE_COUNT, NAME


WEATHER_RANGES = {
    "Temperature(F)": (-100, 140),
    "Humidity(%)": (0, 100),
    "Pressure(in)": (20, 35),
    "Visibility(mi)": (0, 50),
    "Wind_Speed(mph)": (0, 150),
}
COORDINATES = ("Start_Lat", "Start_Lng")
CATEGORIES = ("State", "Wind_Direction", "Weather_Condition", "Sunrise_Sunset")
BOOLEANS = (
    "Amenity", "Bump", "Crossing", "Give_Way", "Junction", "No_Exit", "Railway",
    "Roundabout", "Station", "Stop", "Traffic_Calming", "Traffic_Signal", "Turning_Loop",
)
SOURCE_COLUMNS = ("Start_Time", *COORDINATES, *WEATHER_RANGES, *CATEGORIES, *BOOLEANS,
                  "City", "County", "Street")


def clean_text(values):
    return values.astype("string").str.strip().replace("", pd.NA)


def clean_source(frame):
    """Normalize the notebook's source fields without using a target value."""
    source = frame.reindex(columns=SOURCE_COLUMNS).reset_index(drop=True)
    if not pd.api.types.is_datetime64_dtype(source["Start_Time"]):
        source["Start_Time"] = pd.to_datetime(source["Start_Time"], format="mixed", errors="coerce")
    for name in COORDINATES:
        source[name] = pd.to_numeric(source[name], errors="coerce").astype("float64")
    for name, (low, high) in WEATHER_RANGES.items():
        values = pd.to_numeric(source[name], errors="coerce")
        source[name] = values.where(values.between(low, high))
    for name in (*CATEGORIES, "City", "County", "Street"):
        source[name] = clean_text(source[name])
    boolean_map = {"true": 1, "false": 0, "1": 1, "0": 0, "1.0": 1, "0.0": 0}
    for name in BOOLEANS:
        source[name] = clean_text(source[name]).str.lower().map(boolean_map).astype("float32")
    return source


@dataclass(frozen=True)
class InferenceResult:
    dataset_severity: np.ndarray
    clusters: np.ndarray
    raw_probabilities: np.ndarray


class RandomForestRelease:
    def __init__(self, bundle, paths, history):
        self.bundle, self.history_tables = bundle, history
        if self.bundle["selected_model_name"] != NAME:
            raise ValueError("Unexpected fitted model name")
        self.forest = self.bundle["random_forest"]
        self.forest.n_jobs = 1
        self.kmeans = self.bundle["kmeans"]
        self.parameters = pd.read_csv(
            paths["Project_K_Numerical_Parameters.csv"], float_precision="round_trip",
        ).set_index("Feature")
        self.boolean_modes = pd.read_csv(paths["Project_K_Boolean_Parameters.csv"]).set_index(
            "Feature",
        )["Imputation_Value"]
        self.vocabularies = pd.read_csv(
            paths["Project_K_Category_Vocabulary.csv"], keep_default_na=False,
        ).groupby("Feature", sort=False)["Category"].agg(list).to_dict()
        self.encoded_columns = pd.read_csv(paths["Project_K_Feature_Columns.csv"])["Feature"].tolist()
        self.final_columns = self.bundle["random_forest_input_columns"]
        self.class_order = self.forest.classes_
        self.multipliers = np.asarray(self.bundle["class_multipliers"])
        inverse = {internal: dataset for dataset, internal in self.bundle["severity_mapping"].items()}
        self.dataset_labels = np.array([inverse[code] for code in self.class_order])
        if (
            self.encoded_columns != self.bundle["encoded_input_columns"]
            or self.final_columns != list(self.forest.feature_names_in_)
            or len(self.final_columns) != FEATURE_COUNT
            or len(self.forest.estimators_) != 120
            or self.forest.n_estimators != 120
            or self.class_order.tolist() != list(CLASS_ORDER)
            or self.multipliers.tolist() != list(DECISION_MULTIPLIERS)
            or self.bundle["kmeans_feature_mode"] != "onehot"
            or not self.bundle["kmeans_used_by_classifier"]
            or not np.array_equal(self.class_order, self.bundle["class_multiplier_classes"])
            or self.dataset_labels.tolist() != list(DATASET_LABELS)
        ):
            raise ValueError("Fitted RF feature order or label schema differs from the release")

    def common_features(self, source):
        parameters = self.parameters
        numerical = source[list(COORDINATES) + list(WEATHER_RANGES)].copy()
        for name in numerical:
            settings = parameters.loc[name]
            numerical[name] = numerical[name].clip(settings["Clip_Lower"], settings["Clip_Upper"])
        date = source["Start_Time"].dt
        for name, values, period in (
            ("Hour", date.hour, 24), ("Day", date.dayofweek, 7), ("Month", date.month - 1, 12),
        ):
            theta = 2 * np.pi * values / period
            numerical[f"{name}_Sin"] = np.sin(theta)
            numerical[f"{name}_Cos"] = np.cos(theta)
        numerical["Is_Weekend"] = date.dayofweek >= 5
        numerical = numerical.fillna(parameters["Median"])
        booleans = source[list(BOOLEANS)].fillna(self.boolean_modes)
        categorical = {}
        for name, vocabulary in self.vocabularies.items():
            values = source[name].fillna("__MISSING__")
            values = values.where(values.isin(vocabulary), "__OTHER__")
            categorical[name] = pd.Categorical(values, categories=vocabulary)
        encoded = pd.concat([
            numerical, booleans, pd.get_dummies(pd.DataFrame(categorical), dtype=np.float32),
        ], axis=1).loc[:, self.encoded_columns].astype("float32")
        scaled = encoded.copy()
        scale_columns = parameters.index
        scaled[scale_columns] = (
            scaled[scale_columns] - parameters["Mean"].astype("float32")
        ) / parameters["Std"].astype("float32")
        return encoded, scaled

    def historical_features(self, source, lookup):
        bundle = self.bundle
        state, county, city, street = [
            source[name].str.lower() for name in ("State", "County", "City", "Street")
        ]
        keys = {"City": state + "|" + city, "County": state + "|" + county,
                "Street": state + "|" + city + "|" + street}
        for name, precision in (("Location", "gps_decimals"), ("Location_Fine", "gps_fine_decimals")):
            lat = source["Start_Lat"].round(bundle[precision]).astype("string")
            lng = source["Start_Lng"].round(bundle[precision]).astype("string")
            keys[name] = lat + "|" + lng
        values = {}
        smooth = bundle["history_smoothing"]
        timestamps = source["Start_Time"].dt.as_unit("us", round_ok=False).astype("int64")
        for level in bundle["history_levels"]:
            count, total, high = lookup.lookup(
                level, keys[level].fillna("__UNKNOWN__"), timestamps,
            )
            values[f"{level}_Accident_Count"] = count
            values[f"{level}_Avg_Severity"] = (total + 2 * smooth) / (count + smooth)
            values[f"{level}_High_Severity_Ratio"] = (high + smooth / 3) / (count + smooth)
        return pd.DataFrame(values, dtype="float32")

    def road_types(self, source):
        street = source["Street"].str.upper()
        road = pd.Series("Other", index=source.index)
        road[street.isna() | street.isin(["__MISSING__", "UNKNOWN", "NAN", "NONE"])] = "Unknown"
        for name, pattern in self.bundle["road_patterns"].items():
            road[road.eq("Other") & street.str.contains(pattern, na=False)] = name
        return road

    def cluster_matrix(self, scaled):
        return scaled[self.bundle["kmeans_feature_columns"]].to_numpy(dtype="float32")

    def transform(self, source_rows, timing=None):
        started = perf_counter()
        source = clean_source(source_rows)
        encoded, scaled = self.common_features(source)
        missing_columns = self.bundle["missingness_columns"]
        missing = source[[name.removeprefix("Missing_") for name in missing_columns]].isna()
        missing.columns = missing_columns
        road = self.road_types(source)
        road_features = pd.DataFrame({
            f"Road_{name}": road.eq(name).astype("float32") for name in self.bundle["road_types"]
        })
        before_cluster = perf_counter()
        clusters = self.kmeans.predict(self.cluster_matrix(scaled))
        after_cluster = perf_counter()
        cluster_features = pd.DataFrame(
            np.eye(self.kmeans.n_clusters, dtype=np.float32)[clusters],
            columns=[f"KM_Cluster_{index}" for index in range(self.kmeans.n_clusters)],
        )
        before_history = perf_counter()
        with self.history_tables.snapshot() as lookup:
            historical = self.historical_features(source, lookup)
        after_history = perf_counter()
        features = pd.concat([
            encoded, missing.astype("float32"), historical,
            road_features, cluster_features,
        ], axis=1)
        if list(features.columns) != self.final_columns:
            raise ValueError("Inferred RF input columns differ from the verified schema")
        if timing is not None:
            timing["kmeans_ms"] = (after_cluster - before_cluster) * 1000
            timing["mysql_lookup_ms"] = (after_history - before_history) * 1000
            timing["preprocessing_ms"] = (before_cluster - started + before_history - after_cluster
                                           + perf_counter() - after_history) * 1000
        return features, clusters

    def predict(self, source_rows, timing=None):
        transformed = self.transform(source_rows, timing)
        started = perf_counter()
        result = self.predict_transformed(*transformed)
        if timing is not None:
            timing["forest_ms"] = (perf_counter() - started) * 1000
        return result

    def predict_transformed(self, features, clusters):
        probabilities = self.forest.predict_proba(features)
        labels = self.dataset_labels[np.argmax(probabilities * self.multipliers, axis=1)]
        return InferenceResult(labels, clusters, probabilities)
