"""Online routes with independent, revision-scoped MySQL evidence."""
from dataclasses import replace
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from pymysql import MySQLError

from backend.api.citizen import MAX_ID, RouteQuery, compare_routes
from backend.api.response_models import ApiResponse, CatalogLocation, RouteComparison, error_responses
from backend.database.connection import read_snapshot, transaction
from backend.routing.catalogue import coverage, eligible, pilot_city
from backend.routing.evidence import CORRIDOR, current_revision, evaluate, summary
from backend.routing.geo import bounds, distance
from backend.routing.geography import (GEOGRAPHY_PATTERN, automatic_locations, cities as geographical_cities,
                                       context as geographical_context,
                                       historical_points, road_choices, saved_locations, source_choice, states as geographical_states)
from backend.routing.providers import OSRM, PlaceSearch, ProviderError
from backend.routing.store import PILOTS

router = APIRouter(prefix="/routing", tags=["online routing"])
CityId = Annotated[int, Field(gt=0, le=MAX_ID)]
PlaceId = Annotated[int, Field(gt=0, le=MAX_ID)] | Annotated[str, Field(pattern=r"^(?:(?:hist|road):)?[a-f0-9]{32}$")]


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


GeographyId = Annotated[str, Field(pattern=GEOGRAPHY_PATTERN)]


class GeographyState(ApiResponse):
    code: str
    name: str


class GeographyCity(ApiResponse):
    id: GeographyId
    name: str
    label: str
    context: str
    latitude: float | None
    longitude: float | None
    source: str
    aliases: list[str]


class GeographyOptions(ApiResponse):
    latitude: float
    longitude: float
    items: list[Place]
    offline_map_city_id: int | None
    total: int
    next_offset: int | None


class StoredChoice(ApiResponse):
    kind: Literal["place"]
    id: PlaceId


class MapChoice(ApiResponse):
    kind: Literal["map"]
    latitude: Annotated[float, Field(ge=-85, le=85)]
    longitude: Annotated[float, Field(ge=-180, le=180)]


Choice = Annotated[StoredChoice | MapChoice, Field(discriminator="kind")]


class JourneyQuery(ApiResponse):
    geography_id: GeographyId
    origin: Choice
    destination: Choice
    departure: str | None = Field(None, min_length=16, max_length=35)


class OnlineRouting:
    def __init__(self, config):
        self.config = config
        self.osrm = OSRM(config) if config.osrm_url else None
        self.search = PlaceSearch(config) if config.search_url else None
        self.secondary = (OSRM(replace(config, osrm_url=config.osrm_fallback_url, osrm_fallback_url=""))
                          if config.osrm_fallback_url else None)

    def route(self, endpoints):
        for provider in (self.osrm, self.secondary):
            if provider is not None:
                cached = provider.cache.get(endpoints)
                if cached is not None:
                    return provider, cached, True
        failure = ProviderError("Routing service is temporarily unavailable.")
        snap_failure = None
        for provider in (self.osrm, self.secondary):
            if provider is not None:
                try:
                    result, cached = provider.route(endpoints)
                    return provider, result, cached
                except ProviderError as exc:
                    if exc.status == 422:
                        snap_failure = exc
                    failure = exc
        raise snap_failure or failure


@router.get("/config", response_model=RoutingConfig)
def configuration(request: Request):
    service = request.app.state.online
    config = service.config
    provider = service.osrm or service.secondary
    return {"online": provider is not None, "provider": provider.name if provider else None,
            "place_search": bool(provider and service.search), "offline_fallback": config.offline_fallback,
            "tile_url": config.tile_url or None, "tile_credit": config.tile_credit, "tile_credit_url": config.tile_credit_url}


def city_context(db, city_id):
    city = pilot_city(db, city_id)
    if city is None:
        raise HTTPException(404, "City was not found in the historical catalogue.")
    db.execute("SELECT name FROM states WHERE code=%s", (city["state"],))
    return dict(city, state_name=db.fetchone()["name"])


def context_for(db, providers, key):
    if not key.startswith("osm:"):
        return geographical_context(db, key)
    city = providers.search.cities.get(key) if providers.search else None
    if city is None:
        raise HTTPException(404, "This city selection expired. Search for the city again.")
    return city


def search_query(value, message):
    query = " ".join(value.split())
    if len(query) < 2 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise HTTPException(422, message)
    return query


@router.get("/places", response_model=PlaceResults, responses=error_responses(404, 422, 429, 502, 503, 504))
def search_places(request: Request, q: str = Query(min_length=2, max_length=100),
                  city_id: CityId | None = None, geography_id: GeographyId | None = None):
    if (city_id is None) == (geography_id is None):
        raise HTTPException(422, "Select a city first.")
    providers = request.app.state.online
    if not providers.search:
        raise HTTPException(503, "Place search is temporarily unavailable. Choose a location on the map.")
    query = search_query(q, "Enter a valid place or street name.")
    with transaction(request.app.state.settings) as db:
        city = context_for(db, providers, geography_id) if geography_id else city_context(db, city_id)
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
        city["historical_ids"] = [city["id"]]
        catalogue = {row["id"]: row for row in saved_locations(db, city)}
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
    return revision, city, places


def online_endpoint(place, snapped):
    keys = ("id", "name", "label", "longitude", "latitude", "source_name", "source_id", "city", "state")
    return {**{key: place[key] for key in keys}, "road_longitude": snapped[0], "road_latitude": snapped[1],
            "snap_distance_m": round(distance((place["longitude"], place["latitude"]), snapped), 2)}


def pilot_response(request, places, departure):
    city_id = places[0].get("historical_city")
    if city_id is None or city_id != places[1].get("historical_city"):
        return None
    with transaction(request.app.state.settings) as db:
        pilot = pilot_city(db, city_id)
        if not pilot or coverage(pilot) != "partial":
            return None
        allowed = {row["id"] for row in eligible(db, pilot)}
    if any(place["id"] not in allowed for place in places):
        return None
    if not departure:
        departure = datetime.now(ZoneInfo(PILOTS[pilot["state"], pilot["name"]][1])).isoformat()
    fallback = compare_routes(request, RouteQuery(city_id=city_id, origin_id=places[0]["id"],
                                                   destination_id=places[1]["id"], departure=departure))
    for field, place in zip(("origin", "destination"), places, strict=True):
        fallback[field].update({key: place[key] for key in ("state", "city", "source_name")})
    return dict(fallback, provider="native", provider_name="Offline road routing", provider_cached=False,
                provider_ms=0.0, departure_sensitive=True, fallback_reason="These routes were calculated offline.")


def compare_locations(request, revision, places, departure):
    providers = request.app.state.online
    endpoints = tuple((place["longitude"], place["latitude"]) for place in places)
    if distance(*endpoints) < 1:
        raise HTTPException(422, "Choose different pickup and destination locations.")
    started = monotonic()
    try:
        provider, (routes, snapped), cached = providers.route(endpoints)
    except ProviderError as exc:
        if providers.config.offline_fallback and exc.status != 429:
            fallback = pilot_response(request, places, departure)
            if fallback and fallback["routes"]:
                return fallback
        if exc.status == 422:
            raise HTTPException(422, str(exc)) from exc
        if exc.status == 429:
            raise HTTPException(429, "Routing is busy. Please try again shortly.") from exc
        raise HTTPException(503, "Routing service is temporarily unavailable. Please try again.") from exc
    routed = monotonic()
    if routes:
        try:
            checked, evidence = evaluate(request.app.state.settings, [route["geometry"]["coordinates"] for route in routes])
            if revision != checked:
                revision = checked
        except MySQLError:
            evidence = [("unavailable", [])] * len(routes)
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
        "provider": "osrm", "provider_name": provider.name, "provider_cached": cached, "provider_ms": elapsed,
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
        revision, _, places = endpoints_for(request, query)
        return compare_locations(request, revision, places, query.departure)
    finally:
        slots.release()


@router.get("/geography/states", response_model=list[GeographyState], responses=error_responses(503))
def states(request: Request):
    with transaction(request.app.state.settings) as db:
        result = geographical_states(db)
    if not result:
        raise HTTPException(503, "City and state data are temporarily unavailable.")
    return result


@router.get("/geography/cities", response_model=list[GeographyCity], responses=error_responses(404, 422, 503))
def cities(request: Request, state: str = Query(pattern=r"^[A-Z]{2}$")):
    with transaction(request.app.state.settings) as db:
        return geographical_cities(db, state)


@router.get("/geography/find-city", response_model=list[GeographyCity], responses=error_responses(404, 422, 429, 502, 503, 504))
def find_city(request: Request, state: str = Query(pattern=r"^[A-Z]{2}$"), q: str = Query(min_length=2, max_length=100)):
    search = request.app.state.online.search
    if not search:
        raise HTTPException(503, "City search is temporarily unavailable.")
    query = search_query(q, "Enter a valid city name.")
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT name FROM citizen_geography_states WHERE code=%s", (state,))
        row = db.fetchone()
    if row is None:
        raise HTTPException(404, "State was not found.")
    try:
        cities = search.find_city(state, row["name"], query)
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return [{col: city[col] for col in ("id", "name", "label", "context", "latitude", "longitude", "source", "aliases")}
            for city in cities]


@router.get("/geography/locations", response_model=GeographyOptions, responses=error_responses(404, 422, 503))
def locations(request: Request, geography_id: GeographyId, historical: bool = False,
              limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0, le=400)):
    with transaction(request.app.state.settings) as db:
        city = context_for(db, request.app.state.online, geography_id)
        items = historical_points(db, city) if historical else automatic_locations(db, city)
        for item in items:
            item.pop("historical_city", None)
        offline_id = next((key for key in city["historical_ids"]
                           if (pilot := pilot_city(db, key)) and coverage(pilot) == "partial"), None)
    return {"latitude": city["latitude"], "longitude": city["longitude"], "items": items[offset:offset+limit],
            "offline_map_city_id": offline_id, "total": len(items),
            "next_offset": offset + limit if offset + limit < len(items) else None}


def journey_endpoint(db, providers, city, selection):
    if isinstance(selection, MapChoice):
        from hashlib import sha256

        lat, lon = selection.latitude, selection.longitude
        key = sha256(repr((city["id"], lat, lon)).encode()).hexdigest()[:32]
        return source_choice(city, key, "Map selection", f"Map selection ({lat:.5f}, {lon:.5f})", lat, lon,
                             "Map selection", key)
    key = selection.id
    if isinstance(key, int):
        place = next(iter(saved_locations(db, city, key)), None)
    elif key.startswith("hist:"):
        place = next(iter(historical_points(db, city, key)), None)
    elif key.startswith("road:"):
        place = next(iter(road_choices(db, city, key[5:])), None)
    else:
        place = providers.search.places.get((city["id"], key)) if providers.search else None
    if place is None:
        raise HTTPException(422, "A selected location is no longer available. Please choose it again.")
    return place


@router.post("/journey", response_model=OnlineComparison, responses=error_responses(404, 413, 422, 429, 503))
def journey(request: Request, query: JourneyQuery):
    slots = request.app.state.citizen.slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Routing is busy. Please try again shortly.")
    try:
        with transaction(request.app.state.settings) as db:
            read_snapshot(db)
            revision = current_revision(db)
            city = context_for(db, request.app.state.online, query.geography_id)
            places = [journey_endpoint(db, request.app.state.online, city, selection)
                      for selection in (query.origin, query.destination)]
        return compare_locations(request, revision, places, query.departure)
    finally:
        slots.release()
