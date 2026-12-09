"""Validated response contracts for Citizen routing and frozen model inference."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["S1", "S2", "S3"]
RecordedSeverity = Severity | Literal["Unknown"]
RoutingCoverage = Literal["partial", "unavailable"]
EvidenceStatus = Literal["matched", "zero", "partial", "unavailable"]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Position = tuple[Longitude, Latitude]
Bounds = tuple[Latitude, Longitude, Latitude, Longitude]
Meters = Annotated[int | float, Field(ge=0)]
Number = int | float


class ApiResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class ApiError(ApiResponse):
    code: str
    message: str
    requestId: str


def error_responses(*status_codes):
    return {code: {"model": ApiError} for code in status_codes}


class CatalogState(ApiResponse):
    code: str
    name: str
    historical_cities: int
    pilot_cities: int


class CatalogStates(ApiResponse):
    items: list[CatalogState]


class CatalogCity(ApiResponse):
    id: int
    name: str
    routing: RoutingCoverage
    historical_catalogued: bool


class CatalogCities(ApiResponse):
    items: list[CatalogCity]
    next_cursor: int | None


class CatalogLocation(ApiResponse):
    id: int
    name: str
    label: str
    latitude: Latitude
    longitude: Longitude
    road_latitude: Latitude
    road_longitude: Longitude
    snap_distance_m: float
    source_id: str


class CatalogLocations(ApiResponse):
    routing: RoutingCoverage
    items: list[CatalogLocation]
    timezone: str | None
    local_time: str | None


class GeoLineString(ApiResponse):
    type: Literal["LineString"]
    coordinates: Annotated[list[Position], Field(min_length=2)]


class Maneuver(ApiResponse):
    at_m: Meters
    kind: Literal["depart", "arrive", "enter roundabout", "exit roundabout", "U-turn", "right", "left", "continue"]
    road: str | None


class SeverityCounts(ApiResponse):
    S1: int
    S2: int
    S3: int
    Unknown: int


class SeverityPercentages(ApiResponse):
    S1: Number
    S2: Number
    S3: Number
    Unknown: Number


class HistoricalAdvisory(ApiResponse):
    at_m: Meters
    counts: SeverityCounts


class AvailableHistory(ApiResponse):
    status: Literal["matched", "zero"]
    total: int
    counts: SeverityCounts
    percentages: SeverityPercentages
    per_km: float
    advisories: list[HistoricalAdvisory]


class UnavailableHistory(ApiResponse):
    status: Literal["partial", "unavailable"]
    total: None
    counts: None
    percentages: None
    per_km: None
    advisories: Annotated[list[HistoricalAdvisory], Field(max_length=0)]


class ComparedRoute(ApiResponse):
    id: str
    color: Literal["#1676c4", "#7954b3", "#b95d17"]
    geometry: GeoLineString
    distance_m: float
    duration_s: float
    cumulative_m: list[float]
    cumulative_s: list[float]
    maneuvers: list[Maneuver]
    historical: Annotated[AvailableHistory | UnavailableHistory, Field(discriminator="status")]


class RouteTimings(ApiResponse):
    graph: float
    policy: float
    routing: float
    evidence: float


class RouteComparison(ApiResponse):
    status: Literal["available", "timeout", "unavailable"]
    coverage: Literal["partial"]
    bounds: Bounds
    timezone: str
    departure: str
    origin: CatalogLocation
    destination: CatalogLocation
    dataset_revision: int | None
    corridor_m: int
    routes: Annotated[list[ComparedRoute], Field(max_length=3)]
    limitations: list[str]
    timing_ms: RouteTimings


class HistoricalObservation(ApiResponse):
    id: int
    latitude: Latitude
    longitude: Longitude
    severity: RecordedSeverity
    original_severity: int | None
    occurred_at: str | None
    source_timezone: str | None
    description: str | None
    street: str | None
    state: str
    city: str | None
    source_name: str | None
    origin: Literal["historical", "government"]
    distance_m: float
    along_m: float


class RouteObservations(ApiResponse):
    route_id: str
    dataset_revision: int
    status: EvidenceStatus
    total: int | None
    items: list[HistoricalObservation]
    next_cursor: int | None


# Road items retain the compact [minor, [[lon, lat], ...], name] wire format.
RoadLine = tuple[bool, Annotated[list[Position], Field(min_length=2)], str | None]


class RoadGeometry(ApiResponse):
    items: list[RoadLine]
    truncated: bool
    attribution: str


class ModelIdentity(ApiResponse):
    model_id: str
    model_name: str
    model_version: str


class ModelClassMapping(ApiResponse):
    internal: Literal[1, 2, 3]
    original: Literal[2, 3, 4]
    normalized: Severity


ClassOrder = tuple[Literal[1], Literal[2], Literal[3]]
Probability = Annotated[float, Field(ge=0, le=1)]


class ModelStatus(ModelIdentity):
    available: bool
    prediction_ready: bool
    verification_status: Literal["disabled", "pending", "loading", "verified_equivalent", "verification_failed"]
    required_features: tuple[str, ...]
    final_feature_count: int
    class_order: ClassOrder
    severity_mapping: list[ModelClassMapping]


class ModelPrediction(ModelIdentity):
    available: Literal[True]
    input_source: Literal["submitted_features", "original_imported_observation"]
    accident_id: int | None
    recorded_severity: RecordedSeverity | None
    predicted_normalized_severity: Severity
    predicted_original_severity: Literal[2, 3, 4]
    class_order: ClassOrder
    raw_class_probabilities: tuple[Probability, Probability, Probability]
    adjusted_decision_scores: tuple[float, float, float]
    cluster: int
    input_limitations: list[str]
    meaning: str
