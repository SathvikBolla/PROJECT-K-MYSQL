"""Public Government request contracts."""
from datetime import date, datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing_extensions import Annotated

StateCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Id = Annotated[int, Field(ge=1, le=2**53 - 1)]
Version = Annotated[int, Field(ge=1, le=2**53 - 1)]
ManualSeverity = Literal["S1", "S2", "S3"]
RecordedSeverity = Literal["S1", "S2", "S3", "Unknown"]
Origin = Literal["historical", "government"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Geography(Input):
    state: Optional[StateCode] = None
    city_id: Optional[Id] = None
    unassigned: bool = False

    @model_validator(mode="after")
    def scope(self):
        if (self.city_id or self.unassigned) and not self.state or self.city_id and self.unassigned:
            raise ValueError("Choose a state and a single city scope.")
        return self


class Filters(Geography):
    start: Optional[date] = None
    end: Optional[date] = None
    severity: Optional[RecordedSeverity] = None
    origin: Optional[Origin] = None

    @model_validator(mode="after")
    def dates(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("The start date must be on or before the end date.")
        if any(value and not 1900 <= value.year <= 2100 for value in (self.start, self.end)):
            raise ValueError("Use dates between 1900 and 2100.")
        return self


class AccidentFields(Input):
    state: StateCode
    city_id: Id
    latitude: Latitude
    longitude: Longitude
    severity: ManualSeverity
    description: str = Field(min_length=1, max_length=2000)
    occurred_at: Optional[datetime] = None
    street: Optional[str] = Field(None, max_length=255)

    @field_validator("occurred_at")
    @classmethod
    def wall_time(cls, value):
        if value and (value.utcoffset() is not None or not 1900 <= value.year <= 2100):
            raise ValueError("Enter a local date/time between 1900 and 2100.")
        return value


class AccidentCreate(AccidentFields):
    request_key: UUID
    source_reference: Optional[str] = Field(None, max_length=160)


class AccidentReplace(AccidentFields):
    expected_version: Version


class Versioned(Input):
    expected_version: Version


class AccidentPatch(Versioned):
    state: Optional[StateCode] = None
    city_id: Optional[Id] = None
    latitude: Optional[Latitude] = None
    longitude: Optional[Longitude] = None
    severity: Optional[ManualSeverity] = None
    description: Optional[str] = Field(None, min_length=1, max_length=2000)
    occurred_at: Optional[datetime] = None
    street: Optional[str] = Field(None, max_length=255)

    _wall_time = field_validator("occurred_at")(AccidentFields.wall_time.__func__)


class LocationFields(Input):
    state: StateCode
    city_id: Id
    name: str = Field(min_length=1, max_length=255)
    latitude: Latitude
    longitude: Longitude


class LocationCreate(LocationFields):
    request_key: UUID


class LocationPatch(Versioned):
    state: Optional[StateCode] = None
    city_id: Optional[Id] = None
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    latitude: Optional[Latitude] = None
    longitude: Optional[Longitude] = None


class Counts(BaseModel):
    S1: int
    S2: int
    S3: int
    Unknown: int


class Percentages(BaseModel):
    S1: float
    S2: float
    S3: float
    Unknown: float


class SeverityResult(BaseModel):
    revision: Optional[int]
    total: int
    counts: Counts
    percentages: Percentages
    unassigned: int
    bounds: Optional[tuple[float, float, float, float]]
    status: Literal["complete", "empty"]


class SpatialCell(BaseModel):
    id: str
    longitude: float
    latitude: float
    counts: Counts
    total: int
    density_per_km2: float
    width_m: float


class SpatialResult(BaseModel):
    revision: Optional[int]
    cells: list[SpatialCell]
    visible_total: int
    represented_total: int
    grid_level: int
    status: Literal["complete", "partial", "empty"]


class DatasetRecord(BaseModel):
    id: int
    state: str
    city_id: Optional[int]
    city: Optional[str]
    latitude: float
    longitude: float
    source_name: Optional[str]
    source_id: Optional[str]
    version: int
    revision_id: Optional[int]
    change_actor: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]


class AccidentRecord(DatasetRecord):
    severity: RecordedSeverity
    original_severity: Optional[int]
    description: Optional[str]
    occurred_at: Optional[datetime]
    source_timezone: Optional[str]
    street: Optional[str]
    county: Optional[str]
    weather_condition: Optional[str]
    origin: Origin
    source_reference: Optional[str]
    deleted_at: Optional[datetime]


class LocationRecord(DatasetRecord):
    name: str
    active: bool
    deactivated_at: Optional[datetime]
    road_node: Optional[int]
    extract_id: Optional[int]
    snap_distance_m: Optional[float]
    anchor_location_id: Optional[int]
    road_latitude: Optional[float]
    road_longitude: Optional[float]
    routing: Literal["deactivated", "validated", "pending", "unsupported"]


class Page(BaseModel):
    revision: Optional[int]
    next_offset: Optional[int]


class AccidentPage(Page):
    items: list[AccidentRecord]


class LocationPage(Page):
    items: list[LocationRecord]


class AccidentMutation(BaseModel):
    revision: int
    item: AccidentRecord
    replayed: bool = False


class LocationMutation(BaseModel):
    revision: int
    item: LocationRecord
    replayed: bool = False
