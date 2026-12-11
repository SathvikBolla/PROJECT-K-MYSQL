"""Online routes with independent, revision-scoped MySQL evidence."""
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from pymysql import MySQLError

from backend.api.citizen import MAX_ID, RouteQuery, compare_routes
from backend.api.response_models import ApiResponse, CatalogLocation, RouteComparison, error_responses
from backend.database.connection import read_snapshot, transaction
from backend.routing.catalogue import eligible, pilot_city
from backend.routing.evidence import CORRIDOR, current_revision, evaluate, summary
from backend.routing.geo import bounds, distance
from backend.routing.providers import OSRM, PlaceSearch, ProviderError

router = APIRouter(prefix="/routing", tags=["online routing"])
CityId = Annotated[int, Field(gt=0, le=MAX_ID)]
PlaceId = Annotated[int, Field(gt=0, le=MAX_ID)] | Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class RoutingConfig(ApiResponse):
    online: bool
    place_search: bool
    offline_fallback: bool
    provider: str | None
    tile_url: str | None
    tile_credit: str
    tile_credit_url: str


class Place(ApiResponse):
    id: PlaceId
    name: str
    label: str
    longitude: float
    latitude: float
    city: str
    state: str
    source_name: str
    source_id: str


class PlaceResults(ApiResponse):
    items: list[Place]
    status: Literal["available", "location_unavailable"]
    cached: bool
    provider_ms: float


class OnlineEndpoint(CatalogLocation):
    id: PlaceId
    source_name: str
    city: str
    state: str


class OnlineComparison(RouteComparison):
    status: Literal["available", "no_route", "timeout", "unavailable"]
    coverage: Literal["online", "partial"]
    origin: OnlineEndpoint
    destination: OnlineEndpoint
    timezone: str | None
    departure: str | None
    provider: Literal["osrm", "native"]
    provider_name: str
    provider_cached: bool
    provider_ms: float
    departure_sensitive: bool
    fallback_reason: str | None


class OnlineQuery(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    city_id: CityId
    origin_id: PlaceId
    destination_id: PlaceId
    departure: str | None = Field(None, min_length=16, max_length=35)


class OnlineRouting:
    def __init__(self, config):
        self.config = config
        self.osrm = OSRM(config) if config.osrm_url else None
        self.search = PlaceSearch(config) if config.search_url else None


@router.get("/config", response_model=RoutingConfig)
def configuration(request: Request):
    service = request.app.state.online
    config = service.config
    return {"online": service.osrm is not None, "provider": service.osrm.name if service.osrm else None,
            "place_search": bool(service.osrm and service.search), "offline_fallback": config.offline_fallback,
            "tile_url": config.tile_url or None, "tile_credit": config.tile_credit, "tile_credit_url": config.tile_credit_url}


def city_context(db, city_id):
    city = pilot_city(db, city_id)
    if city is None:
        raise HTTPException(404, "City was not found in the historical catalogue.")
    db.execute("SELECT name FROM states WHERE code=%s", (city["state"],))
    return dict(city, state_name=db.fetchone()["name"])


@router.get("/places", response_model=PlaceResults, responses=error_responses(404, 422, 429, 502, 503, 504))
def search_places(request: Request, city_id: CityId, q: str = Query(min_length=2, max_length=100)):
    providers = request.app.state.online
    if not providers.search or not providers.osrm:
        raise HTTPException(503, "Online place search is not configured.")
    query = " ".join(q.split())
    if len(query) < 2 or any(ord(char) < 32 or ord(char) == 127 for char in q):
        raise HTTPException(422, "Enter a valid place or street name.")
    with transaction(request.app.state.settings) as db:
        city = city_context(db, city_id)
    started = monotonic()
    try:
        items, cached = providers.search.search(city, query)
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return {"items": items, "cached": cached, "provider_ms": round(1000 * (monotonic() - started), 1),
            "status": "available" if items else "location_unavailable"}


def endpoints_for(request, query):
    if query.origin_id == query.destination_id:
        raise HTTPException(422, "Choose different pickup and destination locations.")
    with transaction(request.app.state.settings) as db:
        read_snapshot(db)
        revision = current_revision(db)
        city = city_context(db, query.city_id)
        catalogue = {row["id"]: row for row in eligible(db, city)}
    search = request.app.state.online.search
    places = []
    for key in (query.origin_id, query.destination_id):
        if isinstance(key, int):
            place = catalogue.get(key)
        else:
            place = search.places.get((city["id"], key)) if search else None
        if place is None:
            raise HTTPException(422, "A selected location is unavailable. Search again or choose an active catalogue location.")
        places.append(dict(place, state=city["state"], city=city["name"]))
    return revision, places


def online_endpoint(place, snapped):
    keys = ("id", "name", "label", "longitude", "latitude", "source_name", "source_id", "city", "state")
    return {**{key: place[key] for key in keys}, "road_longitude": snapped[0], "road_latitude": snapped[1],
            "snap_distance_m": round(distance((place["longitude"], place["latitude"]), snapped), 2)}


def compare_online(request, query):
    providers = request.app.state.online
    revision, places = endpoints_for(request, query)
    if providers.osrm is None:
        raise HTTPException(503, "Online routing is not configured. Use offline routing where available.")
    endpoints = tuple((place["longitude"], place["latitude"]) for place in places)
    if distance(*endpoints) < 1:
        raise HTTPException(422, "Pickup and destination refer to the same point.")
    started = monotonic()
    try:
        (routes, snapped), cached = providers.osrm.route(endpoints)
    except ProviderError as exc:
        if (exc.status != 429 and providers.config.offline_fallback and query.departure
                and all(isinstance(place["id"], int) for place in places)):
            fallback = compare_routes(request, RouteQuery.model_validate(query.model_dump()))
            for field, place in zip(("origin", "destination"), places, strict=True):
                fallback[field].update({key: place[key] for key in ("state", "city", "source_name")})
            return dict(fallback, provider="native", provider_name="Offline pilot routing", provider_cached=False,
                        provider_ms=round(1000 * (monotonic() - started), 1), departure_sensitive=True,
                        fallback_reason="Online routing was unavailable. Both locations qualify for the offline pilot.")
        raise HTTPException(exc.status, str(exc)) from exc
    routed = monotonic()
    if routes:
        try:
            checked, evidence = evaluate(request.app.state.settings, [route["geometry"]["coordinates"] for route in routes])
        except MySQLError:
            with transaction(request.app.state.settings) as db:
                checked = current_revision(db)
            evidence = [("unavailable", [])] * len(routes)
        if revision != checked:
            raise HTTPException(409, "The dataset changed during comparison. Find routes again.")
    else:
        evidence = []
    output = []
    for route, (status, rows) in zip(routes, evidence, strict=True):
        output.append(dict(route, historical=summary(status, rows, route["distance_m"])))
        request.app.state.citizen.save(route["id"], revision, (status, rows))
    elapsed = round(1000 * (routed - started), 1)
    boxes = [bounds(route["geometry"]["coordinates"]) for route in routes] or [bounds(snapped)]
    south, west, north, east = zip(*boxes)
    return {
        "status": "available" if routes else "no_route", "coverage": "online",
        "bounds": (min(south), min(west), max(north), max(east)),
        "timezone": None, "departure": None, "dataset_revision": revision, "corridor_m": CORRIDOR,
        "origin": online_endpoint(places[0], snapped[0]), "destination": online_endpoint(places[1], snapped[1]),
        "routes": output, "timing_ms": {"graph": 0.0, "policy": 0.0, "routing": elapsed,
                                       "evidence": round(1000 * (monotonic() - routed), 1)},
        "provider": "osrm", "provider_name": providers.osrm.name, "provider_cached": cached, "provider_ms": elapsed,
        "departure_sensitive": False, "fallback_reason": None,
        "limitations": ["OSRM uses its configured road profile and estimated speeds. Departure time and live traffic do not affect this route."],
    }


@router.post("/compare", response_model=OnlineComparison,
             responses=error_responses(404, 409, 413, 422, 429, 502, 503, 504))
def compare(request: Request, query: OnlineQuery):
    slots = request.app.state.citizen.slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Routing is busy. Try again shortly.")
    try:
        return compare_online(request, query)
    finally:
        slots.release()
