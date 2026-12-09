"""Login-free status and protected optional predictions from the frozen release."""
from datetime import datetime
import json
from math import isfinite
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from backend.api.response_models import ModelPrediction, ModelStatus, error_responses
from backend.database.connection import read_snapshot, transaction
from backend.ml.release import CLASS_ORDER, DATASET_LABELS, FEATURE_COUNT, MODEL_ID, NAME, VERSION

router = APIRouter(prefix="/ml", tags=["model"])
INSUFFICIENT = "Prediction unavailable — insufficient model inputs."
REQUIRED = ("Start_Time", "Start_Lat", "Start_Lng", "State")
SEVERITY = {2: "S1", 3: "S2", 4: "S3"}


class Features(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    Start_Time: Optional[datetime] = None
    Start_Lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    Start_Lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    State: Optional[str] = Field(None, pattern="^[A-Z]{2}$")
    temperature: Optional[float] = Field(None, alias="Temperature(F)", allow_inf_nan=False)
    humidity: Optional[float] = Field(None, alias="Humidity(%)", allow_inf_nan=False)
    pressure: Optional[float] = Field(None, alias="Pressure(in)", allow_inf_nan=False)
    visibility: Optional[float] = Field(None, alias="Visibility(mi)", allow_inf_nan=False)
    wind_speed: Optional[float] = Field(None, alias="Wind_Speed(mph)", allow_inf_nan=False)
    Wind_Direction: Optional[str] = Field(None, max_length=64)
    Weather_Condition: Optional[str] = Field(None, max_length=128)
    Sunrise_Sunset: Optional[str] = Field(None, max_length=32)
    City: Optional[str] = Field(None, max_length=128)
    County: Optional[str] = Field(None, max_length=128)
    Street: Optional[str] = Field(None, max_length=255)
    Amenity: Optional[bool] = None
    Bump: Optional[bool] = None
    Crossing: Optional[bool] = None
    Give_Way: Optional[bool] = None
    Junction: Optional[bool] = None
    No_Exit: Optional[bool] = None
    Railway: Optional[bool] = None
    Roundabout: Optional[bool] = None
    Station: Optional[bool] = None
    Stop: Optional[bool] = None
    Traffic_Calming: Optional[bool] = None
    Traffic_Signal: Optional[bool] = None
    Turning_Loop: Optional[bool] = None

    @field_validator("Start_Time", mode="before")
    @classmethod
    def require_text_time(cls, value):
        if value is not None and (not isinstance(value, str) or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?", value.strip())):
            raise ValueError("Supply a local date and time")
        return value

    @field_validator("Start_Lat", "Start_Lng", "temperature", "humidity", "pressure", "visibility", "wind_speed",
                     mode="before")
    @classmethod
    def number_not_boolean(cls, value):
        if isinstance(value, bool):
            raise ValueError("A numeric source value is required")
        return value

    @field_validator("Start_Time")
    @classmethod
    def local_time(cls, value):
        if value is not None and (value.tzinfo is not None or not 1900 <= value.year <= 2100):
            raise ValueError("Use an unzoned local date and time between 1900 and 2100")
        return value


class PredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    features: Optional[Features] = None
    accident_id: Optional[int] = Field(None, ge=1, le=2**53 - 1, strict=True)

    @model_validator(mode="after")
    def select_one_source(self):
        if (self.features is None) == (self.accident_id is None):
            raise ValueError("Supply either features or an accident ID")
        return self


def original_observation(settings, accident_id):
    with transaction(settings) as db:
        read_snapshot(db)
        db.execute("""SELECT source_payload, severity_code
                      FROM accidents WHERE id=%s AND origin='historical' AND deleted_at IS NULL""", (accident_id,))
        row = db.fetchone()
    if not row or not row["source_payload"]:
        raise HTTPException(422, INSUFFICIENT)
    columns = json.loads(row["source_payload"]).get("columns", {})
    try:
        required = Features.model_validate({key: columns.get(key) or None for key in REQUIRED})
    except ValidationError:
        raise HTTPException(422, INSUFFICIENT) from None
    if any(getattr(required, key) is None for key in REQUIRED):
        raise HTTPException(422, INSUFFICIENT)
    return columns, row["severity_code"]


def identity():
    return {"model_id": MODEL_ID, "model_name": NAME, "model_version": VERSION}


@router.get("/model", response_model=ModelStatus)
def model_status(request: Request):
    settings = request.app.state.settings
    can_predict = settings.write_policy.actor(request, capability=True) is not None
    service = request.app.state.inference
    ready = service.get(initialize=can_predict) is not None
    return {**identity(), "available": ready, "prediction_ready": ready and can_predict,
            "verification_status": service.state, "required_features": REQUIRED,
            "final_feature_count": FEATURE_COUNT, "class_order": CLASS_ORDER,
            "severity_mapping": [{"internal": code, "original": label, "normalized": SEVERITY[label]}
                                 for code, label in zip(CLASS_ORDER, DATASET_LABELS)]}


@router.post("/predict", response_model=ModelPrediction, responses=error_responses(403, 413, 422, 429, 503))
def predict(request: Request, query: PredictionRequest):
    if request.app.state.settings.write_policy.actor(request) is None:
        raise HTTPException(403, "Model prediction requires an authorized local demo or trusted private network")
    recorded = None
    if query.accident_id is None:
        columns = query.features.model_dump(by_alias=True, exclude_none=True, mode="json")
        if any(key not in columns for key in REQUIRED):
            raise HTTPException(422, INSUFFICIENT)
        source = "submitted_features"
    else:
        columns, recorded = original_observation(request.app.state.settings, query.accident_id)
        source = "original_imported_observation"
    service = request.app.state.inference
    if not service.capacity.acquire(blocking=False):
        raise HTTPException(429, "Model prediction is busy. Try again shortly.", headers={"Retry-After": "1"})
    try:
        model = service.get(initialize=True)
        if model is None:
            raise HTTPException(503, "Prediction unavailable — frozen model verification or configuration is incomplete.")
        retry_after = service.prediction_retry_after()
        if retry_after:
            raise HTTPException(429, "Model prediction request limit reached. Try again shortly.",
                                headers={"Retry-After": str(retry_after)})
        import pandas as pd
        from backend.ml.inference import SOURCE_COLUMNS, WEATHER_RANGES

        features = {key: value for key, value in columns.items() if key in SOURCE_COLUMNS}
        limitations = []
        if source == "original_imported_observation":
            limitations.append("Uses the original imported observation, including its original time and coordinates.")
        if any(features.get(key) in (None, "") for key in SOURCE_COLUMNS if key not in REQUIRED):
            limitations.append("Some optional source values are missing. Fitted preprocessing handles missing inputs.")
        for key, limits in WEATHER_RANGES.items():
            try:
                value = float(features[key])
            except (KeyError, ValueError, TypeError):
                continue
            if not isfinite(value) or not limits[0] <= value <= limits[1]:
                limitations.append(f"{key} is out of the fitted weather range and is treated as missing.")
        result = model.predict(pd.DataFrame([features]))
        label = int(result.dataset_severity[0])
        raw = result.raw_probabilities[0]
        return {**identity(), "available": True, "input_source": source, "accident_id": query.accident_id,
                "recorded_severity": recorded, "predicted_normalized_severity": SEVERITY[label],
                "predicted_original_severity": label, "class_order": CLASS_ORDER,
                "raw_class_probabilities": tuple(raw.tolist()),
                "adjusted_decision_scores": tuple((raw * model.multipliers).tolist()),
                "cluster": int(result.clusters[0]), "input_limitations": limitations,
                "meaning": "Predicted traffic-impact severity. The recorded severity is a separate observation."}
    finally:
        service.capacity.release()
