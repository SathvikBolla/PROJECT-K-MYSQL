"""Login-free Government analytics and protected dataset operations."""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError

from backend.api.response_models import error_responses
from backend.database.connection import transaction, writer_configured
from backend.government.analytics import MAX_MERCATOR_LAT, severity
from backend.government.locations import mutate_location
from backend.government.management import data_page, mutate_accident, required_record
from backend.government.schemas import (AccidentCreate, AccidentPatch, AccidentReplace, Filters, Geography, Id,
                                         LocationCreate, LocationPatch, Origin, RecordedSeverity, StateCode, Versioned,
                                         SeverityResult, SpatialResult, AccidentPage, AccidentRecord, AccidentMutation,
                                         LocationPage, LocationRecord, LocationMutation)
from backend.routing.evidence import current_revision

router = APIRouter(prefix="/government", tags=["government"])
WRITE_ERRORS = error_responses(403, 404, 409, 413, 422, 503)


class RevisionStatus(BaseModel):
    revision: Optional[int]


class AuditStatus(BaseModel):
    latest_entry: Optional[int]


class WriteStatus(BaseModel):
    enabled: bool
    mode: str


def filters(state: Optional[StateCode] = None, city_id: Optional[Id] = None, unassigned: bool = False,
            start: Optional[date] = None, end: Optional[date] = None,
            severity: Optional[RecordedSeverity] = None, origin: Optional[Origin] = None):
    try:
        return Filters(state=state, city_id=city_id, unassigned=unassigned, start=start, end=end,
                       severity=severity, origin=origin)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]["msg"]) from None


@router.get("/dataset-revision", response_model=RevisionStatus)
def revision(request: Request):
    with transaction(request.app.state.settings) as db:
        return {"revision": current_revision(db)}


@router.get("/audit-status", response_model=AuditStatus)
def audit_status(request: Request):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT MAX(id) AS latest_entry FROM audit_logs")
        return db.fetchone()


@router.get("/write-capability", response_model=WriteStatus)
def write_capability(request: Request):
    settings = request.app.state.settings
    allowed = writer_configured(settings) and settings.write_policy.actor(request, capability=True) is not None
    return {"enabled": allowed, "mode": settings.write_policy.mode}


@router.get("/severity", response_model=SeverityResult)
def severity_distribution(request: Request, scope: Filters = Depends(filters), revision: Optional[Id] = None):
    return severity(request.app.state.settings, scope, revision)


@router.get("/spatial", response_model=SpatialResult)
def spatial(request: Request, south: float = Query(ge=-MAX_MERCATOR_LAT, le=MAX_MERCATOR_LAT),
            north: float = Query(ge=-MAX_MERCATOR_LAT, le=MAX_MERCATOR_LAT),
            west: float = Query(ge=-180, le=180), east: float = Query(ge=-180, le=180),
            zoom: int = Query(ge=3, le=19), scope: Filters = Depends(filters), revision: Optional[Id] = None):
    if not south < north or not west < east:
        raise HTTPException(422, "Invalid geographic viewport.")
    return request.app.state.government.load(request.app.state.settings, scope, revision, (south, west, north, east), zoom)


@router.get("/accidents", response_model=AccidentPage, responses=error_responses(422, 503))
def accidents(request: Request, scope: Filters = Depends(filters), q: str = Query("", max_length=100),
              sort: Literal["newest", "oldest", "date"] = "newest", limit: int = Query(25, ge=1, le=100),
              offset: int = Query(0, ge=0, le=200000)):
    return data_page(request.app.state.settings, entity="accidents", filters=scope, text=q, order=sort,
                     limit=limit, offset=offset)


@router.get("/accidents/{key}", response_model=AccidentRecord, responses=error_responses(404, 422, 503))
def accident(request: Request, key: Id):
    with transaction(request.app.state.settings) as db:
        return required_record(db, "accidents", key)


def write_accident(request, action, model, key=None):
    return mutate_accident(request.app.state.settings, request.state.write_actor, action, model, key)


@router.post("/accidents", response_model=AccidentMutation, status_code=201, responses=WRITE_ERRORS)
def create_accident(request: Request, model: AccidentCreate):
    return write_accident(request, "create", model)


@router.put("/accidents/{key}", response_model=AccidentMutation, responses=WRITE_ERRORS)
def replace_accident(request: Request, key: Id, model: AccidentReplace):
    return write_accident(request, "update", model, key)


@router.patch("/accidents/{key}", response_model=AccidentMutation, responses=WRITE_ERRORS)
def update_accident(request: Request, key: Id, model: AccidentPatch):
    return write_accident(request, "update", model, key)


@router.delete("/accidents/{key}", response_model=AccidentMutation, responses=WRITE_ERRORS)
def delete_accident(request: Request, key: Id, model: Versioned):
    return write_accident(request, "delete", model, key)


@router.get("/locations", response_model=LocationPage, responses=error_responses(422, 503))
def locations(request: Request, state: Optional[StateCode] = None, city_id: Optional[Id] = None,
              q: str = Query("", max_length=100), sort: Literal["newest", "oldest", "date"] = "newest",
              limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=200000)):
    try:
        scope = Geography(state=state, city_id=city_id)
    except ValidationError:
        raise HTTPException(422, "Choose a state before filtering by city.") from None
    return data_page(request.app.state.settings, entity="locations", filters=scope, text=q, order=sort,
                     limit=limit, offset=offset)


@router.get("/locations/{key}", response_model=LocationRecord, responses=error_responses(404, 422, 503))
def location(request: Request, key: Id):
    with transaction(request.app.state.settings) as db:
        return required_record(db, "locations", key)


def write_location(request, action, model, key=None):
    return mutate_location(request.app.state.settings, request.app.state.citizen.store,
                           request.state.write_actor, action, model, key)


@router.post("/locations", response_model=LocationMutation, status_code=201, responses=WRITE_ERRORS)
def create_location(request: Request, model: LocationCreate):
    return write_location(request, "create", model)


@router.patch("/locations/{key}", response_model=LocationMutation, responses=WRITE_ERRORS)
def update_location(request: Request, key: Id, model: LocationPatch):
    return write_location(request, "update", model, key)


@router.delete("/locations/{key}", response_model=LocationMutation, responses=WRITE_ERRORS)
def deactivate_location(request: Request, key: Id, model: Versioned):
    return write_location(request, "deactivate", model, key)
