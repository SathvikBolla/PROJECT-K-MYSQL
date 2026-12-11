"""Public, read-only Citizen catalogue, road map and route comparison endpoints."""
from collections import OrderedDict, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from math import isfinite
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from pymysql import MySQLError

from backend.api.response_models import (
    CatalogCities, CatalogLocations, CatalogStates, RoadGeometry, RouteComparison, RouteObservations,
    error_responses,
)
from backend.database.connection import read_snapshot, transaction
from backend.routing.catalogue import CITY_SQL, coverage, eligible, pilot_city
from backend.routing.engine import RoutingLimit, Trip, alternatives, route_metrics
from backend.routing.evidence import CORRIDOR, current_revision, evaluate, summary
from backend.routing.rules import HORIZON_MINUTES
from backend.routing.store import GraphStore, PILOTS

router = APIRouter(tags=["citizen"])
COLORS = ("#1676c4", "#7954b3", "#b95d17")
STATE_RE = r"^[A-Z]{2}$"
MAX_ID = 2**53 - 1


class RouteBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        if scope["method"] == "POST" and path in {"/api/v1/routes/compare", "/api/v1/routing/compare", "/api/v1/routing/journey"}:
            limit = 2048
        elif scope["method"] == "POST" and path == "/api/v1/ml/predict":
            limit = 8192
        elif scope["method"] in {"POST", "PUT", "PATCH", "DELETE"} and path.startswith("/api/v1/government/"):
            limit = 16384
        else:
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                response = JSONResponse({"code": "request_too_large", "message": f"Request exceeds {limit} bytes",
                                         "requestId": scope["state"]["request_id"]}, status_code=413)
                return await response(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body"):
                break
        replied = False

        async def replay():
            nonlocal replied
            if replied:
                return await receive()
            replied = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


class RouteQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city_id: int = Field(gt=0, le=MAX_ID, strict=True)
    origin_id: int = Field(gt=0, le=MAX_ID, strict=True)
    destination_id: int = Field(gt=0, le=MAX_ID, strict=True)
    departure: str = Field(min_length=16, max_length=35)


class CitizenService:
    def __init__(self, settings):
        self.store = GraphStore(settings)
        self.slots = BoundedSemaphore(2)
        self.evidence = OrderedDict()
        self.lock = Lock()

    def save(self, route_id, revision, value):
        key = route_id, revision
        with self.lock:
            self.evidence[key] = value
            self.evidence.move_to_end(key)
            if len(self.evidence) > 96:
                self.evidence.popitem(last=False)

    def get(self, route_id, revision):
        key = route_id, revision
        with self.lock:
            result = self.evidence.get(key)
            if result is not None:
                self.evidence.move_to_end(key)
            return result


def service(request):
    return request.app.state.citizen


def location_public(row):
    return {key: row[key] for key in ("id", "name", "label", "latitude", "longitude",
                                      "road_latitude", "road_longitude", "snap_distance_m", "source_id")}


def local_time(value, zone):
    try:
        if "T" not in value:
            raise ValueError
        requested = datetime.fromisoformat(value.replace("Z", "+00:00"))
        tz = ZoneInfo(zone)
        if not 2000 <= requested.year <= 2100:
            raise ValueError
        if requested.tzinfo is not None:
            return requested.astimezone(tz)
        candidates = [requested.replace(tzinfo=tz, fold=fold) for fold in (0, 1)]
        if (candidates[0].utcoffset() != candidates[1].utcoffset()
                or candidates[0].astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) != requested):
            raise ValueError
        return candidates[0]
    except ValueError:
        raise HTTPException(422, "Enter a valid departure time. Use an explicit offset for daylight-saving transitions.") from None


def require_city(db, city_id):
    city = pilot_city(db, city_id)
    if not city:
        raise HTTPException(404, "City was not found")
    return city


def graph_for(request, city):
    if coverage(city) != "partial":
        raise HTTPException(422, "Native routing is unavailable in this city")
    envelope, zone = PILOTS[city["state"], city["name"]]
    try:
        graph = service(request).store.get(city["extract_id"], city["source_sha256"], envelope)
    except ValueError as exc:
        raise HTTPException(503, "The pilot road graph is unavailable") from exc
    return graph, envelope, zone


@router.get("/catalog/states", response_model=CatalogStates, responses=error_responses(503))
def states(request: Request):
    with transaction(request.app.state.settings) as db:
        db.execute("""SELECT s.code, s.name, COUNT(c.id) AS historical_cities
                      FROM states s LEFT JOIN cities c ON c.state_code=s.code
                      GROUP BY s.code, s.name ORDER BY s.name""")
        rows = db.fetchall()
        db.execute(CITY_SQL + " WHERE b.extract_id IS NOT NULL")
        native = {}
        for city in db:
            if coverage(city) == "partial":
                native[city["state"]] = native.get(city["state"], 0) + 1
    return {"items": [dict(row, pilot_cities=native.get(row["code"], 0)) for row in rows]}


@router.get("/catalog/cities", response_model=CatalogCities, responses=error_responses(404, 422, 503))
def cities(request: Request, state: str = Query(pattern=STATE_RE),
           cursor: int = Query(0, ge=0, le=MAX_ID), limit: int = Query(200, ge=1, le=250)):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT code FROM states WHERE code=%s", (state,))
        if not db.fetchone():
            raise HTTPException(404, "State was not found")
        db.execute(CITY_SQL + " WHERE c.state_code=%s AND c.id>%s ORDER BY c.id LIMIT %s",
                   (state, cursor, limit + 1))
        rows = db.fetchall()
    return {"items": [{"id": row["id"], "name": row["name"], "routing": coverage(row),
                       "historical_catalogued": True} for row in rows[:limit]],
            "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}


@router.get("/catalog/locations", response_model=CatalogLocations, responses=error_responses(404, 422, 503))
def locations(request: Request, city_id: int = Query(gt=0, le=MAX_ID)):
    with transaction(request.app.state.settings) as db:
        city = require_city(db, city_id)
        clean = eligible(db, city)
    pilot = PILOTS.get((city["state"], city["name"]))
    return {"routing": coverage(city), "items": [location_public(row) for row in clean],
            "timezone": pilot[1] if pilot else None,
            "local_time": datetime.now(ZoneInfo(pilot[1])).strftime("%Y-%m-%dT%H:%M") if pilot else None}


@router.post("/routes/compare", response_model=RouteComparison,
             responses=error_responses(404, 409, 413, 422, 429, 503))
def compare(request: Request, query: RouteQuery):
    app = service(request)
    if not app.slots.acquire(blocking=False):
        raise HTTPException(429, "Routing is busy. Try again shortly.")
    try:
        return compare_routes(request, query)
    finally:
        app.slots.release()


def compare_routes(request, query):
    started = monotonic()
    settings = request.app.state.settings
    if query.origin_id == query.destination_id:
        raise HTTPException(422, "Choose different pickup and destination locations")
    with transaction(settings) as db:
        read_snapshot(db)
        selection_revision = current_revision(db)
        city = require_city(db, query.city_id)
        if coverage(city) == "unavailable":
            raise HTTPException(422, "Native routing is unavailable in this city")
        places = {row["id"]: row for row in eligible(db, city)}
    origin, destination = places.get(query.origin_id), places.get(query.destination_id)
    if not origin or not destination:
        raise HTTPException(422, "Pickup and destination must be validated locations in this city")
    if origin["road_node"] == destination["road_node"]:
        raise HTTPException(422, "These locations share a road access point. Choose a different pair.")
    graph, envelope, zone = graph_for(request, city)
    loaded = monotonic()
    depart = local_time(query.departure, zone)
    trip = Trip(graph, depart)
    search = monotonic()
    try:
        paths, limited = alternatives(trip, origin["road_node"], destination["road_node"], search + 2.7)
    except KeyError as exc:
        raise HTTPException(422, "The selected road access point is outside the supported pilot envelope") from exc
    except RoutingLimit:
        paths, limited = [], True
    routed = monotonic()
    routes = []
    for path in paths:
        view = route_metrics(trip, path)
        if view["duration_s"] > HORIZON_MINUTES * 60:
            continue
        key = repr((city["source_sha256"], origin["id"], destination["id"],
                    [tuple(graph.edges[i][2:5]) for i in path]))
        routes.append(dict(view, id=sha256(key.encode()).hexdigest()[:32], color=COLORS[len(routes)]))
    try:
        revision, evidence = evaluate(settings, [route["geometry"]["coordinates"] for route in routes])
    except MySQLError:
        with transaction(settings) as db:
            revision = current_revision(db)
        evidence = [("unavailable", []) for _ in routes]
    if revision != selection_revision:
        raise HTTPException(409, "The dataset changed during comparison. Find routes again.")
    for route, (status, rows) in zip(routes, evidence):
        route["historical"] = summary(status, rows, route["distance_m"])
        service(request).save(route["id"], revision, (status, rows))
    return {"status": "available" if routes else "timeout" if limited else "unavailable",
            "coverage": "partial", "bounds": envelope, "timezone": zone, "departure": depart.isoformat(),
            "origin": location_public(origin), "destination": location_public(destination),
            "dataset_revision": revision, "corridor_m": CORRIDOR, "routes": routes,
            "limitations": ["Pilot envelope only. Posted speeds and conservative estimates inform duration.",
                            "Routing uses passenger-car OSM restrictions and conservative closures for unresolved rules.",
                            "The road snap can be separate from the named location. Confirm road and pickup conditions locally."]
                           + (["Alternative search reached its time or work limit."] if limited else []),
            "timing_ms": {"graph": round(1000 * (loaded - started), 1), "policy": round(1000 * (search - loaded), 1),
                          "routing": round(1000 * (routed - search), 1), "evidence": round(1000 * (monotonic() - routed), 1)}}


@router.get("/routes/{route_id}/observations", response_model=RouteObservations,
            responses=error_responses(404, 409, 422, 503))
def observations(request: Request, route_id: str, revision: Optional[int] = Query(None, ge=1, le=MAX_ID),
                 cursor: int = Query(0, ge=0, le=20_000), limit: int = Query(100, ge=1, le=200)):
    if len(route_id) != 32 or any(ch not in "0123456789abcdef" for ch in route_id):
        raise HTTPException(422, "Invalid route ID")
    with transaction(request.app.state.settings) as db:
        if revision != current_revision(db):
            raise HTTPException(409, "The dataset changed. Find routes again to refresh the evidence.")
    result = service(request).get(route_id, revision)
    if not result:
        raise HTTPException(404, "The comparison expired. Find routes again.")
    status, rows = result
    total = len(rows) if status in {"matched", "zero"} else None
    return {"route_id": route_id, "dataset_revision": revision, "status": status, "total": total,
            "items": rows[cursor:cursor + limit], "next_cursor": cursor + limit if cursor + limit < len(rows) else None}


@router.get("/map/roads", response_model=RoadGeometry, responses=error_responses(404, 422, 503))
def map_roads(request: Request, city_id: int = Query(gt=0, le=MAX_ID),
              south: float = Query(ge=-90, le=90), north: float = Query(ge=-90, le=90),
              west: float = Query(ge=-180, le=180), east: float = Query(ge=-180, le=180),
              detail: int = Query(1, ge=0, le=2)):
    if not (all(map(isfinite, (south, north, west, east))) and 0 < north-south <= .19 and 0 < east-west <= .24):
        raise HTTPException(422, "Invalid or oversized pilot map viewport")
    with transaction(request.app.state.settings) as db:
        city = require_city(db, city_id)
    graph, _, _ = graph_for(request, city)
    ranks = {name: index for index, name in enumerate(
        ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "service"))}
    segments = defaultdict(dict)
    for edge in graph.edges:
        highway = graph.tags[edge.way].get("highway", "")
        rank = ranks.get(highway.removesuffix("_link"), 7)
        if rank > (4 if detail == 0 else 7 if detail == 1 else 8):
            continue
        a, b = graph.nodes[edge.start], graph.nodes[edge.end]
        if max(a[0], b[0]) < west or min(a[0], b[0]) > east or max(a[1], b[1]) < south or min(a[1], b[1]) > north:
            continue
        if edge.direction == -1:
            a, b = b, a
        segments[(rank, edge.way, edge.name)][edge.segment] = (a, b)
    items, count = [], 0
    truncated = False
    for (rank, _, name), group in sorted(segments.items(), key=lambda item: item[0][:2]):
        lines = []
        for _, (a, b) in sorted(group.items()):
            if lines and lines[-1][-1] == a:
                lines[-1].append(b)
            else:
                lines.append([a, b])
        for line in lines:
            if count + len(line) > 12000 or len(items) >= 2000:
                truncated = True
                break
            items.append((rank > 4, line, name if detail == 2 else None))
            count += len(line)
        if truncated:
            break
    return {"items": items, "truncated": truncated, "attribution": "© OpenStreetMap contributors"}
