"""Bounded OSRM and Nominatim-compatible provider adapters."""
from bisect import bisect_left
from contextlib import contextmanager
import fcntl
from collections import OrderedDict, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from math import isfinite
from threading import BoundedSemaphore, Lock
from time import monotonic
from tempfile import gettempdir
from urllib.parse import urlsplit

import httpx

from backend.routing.geo import distance
from backend.routing.geography import place_key
from backend.routing.provider_config import PUBLIC_HOSTS, PUBLIC_OSRM, PUBLIC_SEARCH

ROUTE_TTL = 1800
SEARCH_TTL = 3600
MAX_PROVIDER_BYTES = 4 * 1024 * 1024
MAX_COORDINATES = 40_000
MAX_SNAP_M = 200
COLORS = ("#1676c4", "#7954b3", "#b95d17")
DIRECTIONS = {"left", "right", "slight left", "slight right", "sharp left", "sharp right", "straight", "uturn"}
STEP_TYPES = {"turn", "new name", "depart", "arrive", "merge", "on ramp", "off ramp", "fork", "end of road",
              "continue", "roundabout", "rotary", "roundabout turn", "notification", "exit roundabout", "exit rotary"}


class ProviderError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


class SnapLimit(ValueError):
    """A selected coordinate is beyond the permitted driving-road snap."""


class RecentValues:
    def __init__(self, size, ttl):
        self.size, self.ttl = size, ttl
        self.entries = OrderedDict()
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            row = self.entries.get(key)
            if row and row[0] > monotonic():
                self.entries.move_to_end(key)
                return row[1]
            self.entries.pop(key, None)
        return None

    def put(self, key, value):
        with self.lock:
            self.entries[key] = (monotonic() + self.ttl, value)
            self.entries.move_to_end(key)
            if len(self.entries) > self.size:
                self.entries.popitem(last=False)


class ProviderHTTP:
    def __init__(self, config, *, transport=None):
        self.config, self.transport = config, transport
        self.slots = BoundedSemaphore(config.concurrency)
        self.lock = Lock()
        self.next_request = 0

    def get(self, url, params, *, allow_bad_request=False):
        if not self.slots.acquire(blocking=False):
            raise ProviderError("The provider request queue is full. Try again shortly.", 429)
        try:
            with self.lock:
                now = monotonic()
                if now < self.next_request:
                    raise ProviderError("The provider is paced. Wait briefly before trying again.", 429)
                self.next_request = now + self.config.pace_seconds
            with self.public_budget(url):
                return self.fetch(url, params, allow_bad_request)
        finally:
            self.slots.release()

    @contextmanager
    def public_budget(self, url):
        host = urlsplit(url).hostname
        if host not in PUBLIC_HOSTS:
            yield
            return
        # Local demo listeners share the public service's allowance. Separate
        # hosts/containers need a single approved shared upstream gateway.
        directory = Path(gettempdir()) / f"project-k-provider-budget-{os.getuid()}"
        try:
            directory.mkdir(mode=0o700, exist_ok=True)
            info = directory.lstat()
            if directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise OSError("Unsafe provider budget directory")
            name = "geocoding" if host == "nominatim.openstreetmap.org" else "routing"
            fd = os.open(directory / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise ProviderError("The shared local provider budget is unavailable.") from exc
        with os.fdopen(fd, "r+") as ledger:
            try:
                fcntl.flock(ledger, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ProviderError("The shared provider queue is busy. Try again shortly.", 429) from exc
            try:
                previous = float(ledger.read(100) or "0")
            except ValueError:
                previous = 0
            now = monotonic()
            if now < previous < now + 3601:
                raise ProviderError("The shared provider is paced. Try again shortly.", 429)
            self.next_request = max(self.next_request, now + self.config.pace_seconds)
            ledger.seek(0)
            ledger.write(str(self.next_request))
            ledger.truncate()
            ledger.flush()
            try:
                yield
            finally:
                ledger.seek(0)
                ledger.write(str(self.next_request))
                ledger.truncate()

    def fetch(self, url, params, allow_bad_request):
        config = self.config
        deadline = monotonic() + config.connect_timeout + config.read_timeout
        try:
            with httpx.Client(timeout=httpx.Timeout(config.read_timeout, connect=config.connect_timeout),
                              headers={"User-Agent": config.user_agent, "Accept": "application/json",
                                       "Accept-Encoding": "identity"}, follow_redirects=False,
                              trust_env=False, transport=self.transport) as client:
                with client.stream("GET", url, params=params) as response:
                    if response.status_code == 429:
                        delay = response.headers.get("Retry-After", "30")
                        with self.lock:
                            self.next_request = max(self.next_request, monotonic() + (
                                min(3600, max(1, int(delay))) if delay.isdecimal() and len(delay) <= 6 else 30))
                        raise ProviderError("The upstream provider is rate limiting requests. Try again later.", 429)
                    if response.status_code != 200 and not (allow_bad_request and response.status_code == 400):
                        raise ProviderError("The external provider is unavailable.")
                    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                        raise ProviderError("The external provider returned an unsupported encoding.", 502)
                    body = bytearray()
                    chunks = (response.content,) if response.is_stream_consumed else response.iter_raw(chunk_size=65536)
                    for chunk in chunks:
                        if monotonic() > deadline:
                            raise ProviderError("The external provider timed out.", 504)
                        if len(body) + len(chunk) > MAX_PROVIDER_BYTES:
                            raise ProviderError("The external provider response exceeded the size limit.", 502)
                        body.extend(chunk)
                    return json.loads(body)
        except httpx.TimeoutException as exc:
            raise ProviderError("The external provider timed out.", 504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("The external provider is unavailable.") from exc
        except (ValueError, RecursionError) as exc:
            raise ProviderError("The external provider returned invalid JSON.", 502) from exc


def numeric(value, *, low=0, high=1_000_000):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise ValueError("Invalid provider metric")
    return float(value)


def point(coordinate):
    if not isinstance(coordinate, (list, tuple)) or len(coordinate) != 2:
        raise ValueError("Expected a longitude and latitude pair")
    lon, lat = coordinate
    return numeric(lon, low=-180, high=180), numeric(lat, low=-85.0511, high=85.0511)


def measured_line(points):
    cumulative = [0.0]
    for a, b in zip(points, points[1:]):
        # An antimeridian jump is outside these map/corridor projection contracts.
        if abs(a[0] - b[0]) > 180:
            raise ValueError("Unsupported antimeridian segment")
        cumulative.append(cumulative[-1] + distance(a, b))
    return cumulative


def route_steps(legs, points, metres, route_seconds):
    if not isinstance(legs, list) or len(legs) != 1 or not isinstance(legs[0], dict):
        raise ValueError("Expected a two-waypoint route")
    steps = legs[0].get("steps")
    if not isinstance(steps, list) or not 2 <= len(steps) <= min(4000, len(points) + 1):
        raise ValueError("Missing or oversized instructions")
    indices = defaultdict(list)
    for index, coords in enumerate(points):
        indices[coords].append(index)
    maneuvers, checkpoints = [], []
    cursor = 0
    for step in steps:
        maneuver = step["maneuver"]
        kind, direction = maneuver["type"], maneuver.get("modifier")
        if kind not in STEP_TYPES or (direction is not None and direction not in DIRECTIONS):
            raise ValueError("Unrecognized navigation maneuver")
        location = point(maneuver["location"])
        if kind == "depart" and not checkpoints and distance(location, points[0]) <= 3:
            cursor = 0
        elif kind == "arrive" and distance(location, points[-1]) <= 3:
            cursor = len(points) - 1
        else:
            hits = indices[location]
            match = bisect_left(hits, cursor)
            if match == len(hits):
                raise ValueError("Navigation maneuver does not follow the road geometry")
            cursor = hits[match]
        road = step["name"]
        if not isinstance(road, str) or len(road) > 255:
            raise ValueError("Malformed road name")
        label = kind if kind in {"depart", "arrive"} or not direction else f"{kind} {direction}"
        maneuvers.append({"at_m": round(metres[cursor], 2), "kind": label, "road": road or None})
        checkpoints.append((cursor, numeric(step["duration"], high=172800)))
    if (checkpoints[0][0] != 0 or checkpoints[-1][0] != len(points) - 1
            or maneuvers[0]["kind"] != "depart" or maneuvers[-1]["kind"] != "arrive"):
        raise ValueError("Navigation instructions must span the geometry")
    total = sum(length for _, length in checkpoints)
    if total <= 0 or abs(total - route_seconds) > max(2, route_seconds * .02):
        raise ValueError("Navigation step duration disagrees with route duration")
    timestamps = [0.0] * len(points)
    elapsed = 0.0
    for (start, length), (end, _) in zip(checkpoints, checkpoints[1:]):
        span = metres[end] - metres[start]
        for index in range(start, end):
            timestamps[index] = (elapsed + length * (metres[index] - metres[start]) / span) * route_seconds / total if span else elapsed
        elapsed += length
    timestamps[-1] = route_seconds
    return maneuvers, timestamps


def normalize_routes(payload, endpoints, provider_key):
    if payload["code"] == "NoSegment":
        raise SnapLimit
    if payload["code"] == "NoRoute":
        return [], endpoints
    if payload["code"] != "Ok" or not 1 <= len(payload["routes"]) <= 12 or len(payload["waypoints"]) != 2:
        raise ValueError("Unexpected route response")
    snapped = [point(waypoint["location"]) for waypoint in payload["waypoints"]]
    if any(distance(a, b) > MAX_SNAP_M + 1 for a, b in zip(endpoints, snapped, strict=True)):
        raise SnapLimit("Road snap exceeds the maximum distance")
    routes, seen = [], set()
    for route in payload["routes"]:
        line = route["geometry"]
        if line["type"] != "LineString" or not isinstance(line["coordinates"], list) or not 2 <= len(line["coordinates"]) <= MAX_COORDINATES:
            raise ValueError("Invalid road geometry")
        points = [point(item) for item in line["coordinates"]]
        if distance(points[0], snapped[0]) > 3 or distance(points[-1], snapped[1]) > 3:
            raise ValueError("Road geometry does not join the snapped waypoints")
        geometry_key = sha256(repr(points).encode()).hexdigest()
        if geometry_key in seen:
            continue
        length = numeric(route["distance"], low=.01)
        duration = numeric(route["duration"], low=.01, high=172800)
        cumulative = measured_line(points)
        if cumulative[-1] <= 0 or abs(cumulative[-1] - length) > max(30, length * .08):
            raise ValueError("Route distance disagrees with road geometry")
        maneuvers, cumulative_time = route_steps(route["legs"], points, cumulative, duration)
        key = (provider_key, endpoints, geometry_key)
        routes.append({"id": sha256(repr(key).encode()).hexdigest()[:32], "color": COLORS[len(routes)],
                       "geometry": {"type": "LineString", "coordinates": points},
                       "distance_m": length, "duration_s": duration, "maneuvers": maneuvers,
                       "cumulative_m": [round(value, 2) for value in cumulative], "cumulative_s": cumulative_time})
        seen.add(geometry_key)
        if len(routes) == 3:
            break
    return routes, snapped


class OSRM:
    def __init__(self, config, *, transport=None):
        self.config = config
        self.http = ProviderHTTP(config, transport=transport)
        self.cache = RecentValues(config.cache_entries, ROUTE_TTL)
        self.name = "OSRM · FOSSGIS" if config.osrm_url == PUBLIC_OSRM else "OSRM"

    def route(self, endpoints):
        cached = self.cache.get(endpoints)
        if cached is not None:
            return cached, True
        coordinates = ";".join(f"{lon:.7f},{lat:.7f}" for lon, lat in endpoints)
        url = f"{self.config.osrm_url}/route/v1/{self.config.profile}/{coordinates}"
        payload = self.http.get(url, {"alternatives": 2, "geometries": "geojson", "overview": "full",
                                     "steps": "true", "generate_hints": "false", "radiuses": "200;200"},
                                allow_bad_request=True)
        try:
            result = normalize_routes(payload, endpoints, (self.config.osrm_url, self.config.profile))
        except SnapLimit as exc:
            raise ProviderError("Please choose a location closer to an accessible road.", 422) from exc
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ProviderError("OSRM returned an invalid or unsupported road route.", 502) from exc
        self.cache.put(endpoints, result)
        return result, False


def as_label(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.casefold().split())


def matches_state(address, state, state_name):
    return address.get("country_code") == "us" and (
        address.get("ISO3166-2-lvl4") == "US-" + state or
        as_label(address.get("state")) == as_label(state_name))


def matches_admin(address, city):
    names = {place_key(as_label(address.get(key))) for key in ("city", "town", "village", "municipality", "hamlet")}
    expected = {place_key(name) for name in (city["name"], *city.get("aliases", []))}
    expected.discard("")
    names.discard("")
    return matches_state(address, city["state"], city["state_name"]) and bool(expected & names)


class PlaceSearch:
    def __init__(self, config, *, transport=None):
        self.config = config
        self.http = ProviderHTTP(config, transport=transport)
        self.cache = RecentValues(config.cache_entries * 4, SEARCH_TTL)
        self.places = RecentValues(config.cache_entries * 32, SEARCH_TTL)
        self.city_queries = RecentValues(config.cache_entries, SEARCH_TTL)
        self.cities = RecentValues(config.cache_entries * 8, SEARCH_TTL)
        self.name = "OpenStreetMap · Nominatim" if config.search_url == PUBLIC_SEARCH else "Nominatim-compatible search"

    def find_city(self, state, state_name, query):
        key = state, as_label(query)
        cached = self.city_queries.get(key)
        if cached is not None:
            for city in cached:
                self.cities.put(city["id"], city)
            return cached
        payload = self.request(f"{query}, {state_name}, United States")
        results = []
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("address"), dict):
                continue
            address = item["address"]
            kind, ref = item.get("osm_type"), item.get("osm_id")
            name, label = item.get("name"), item.get("display_name")
            if (item.get("addresstype") not in {"city", "town", "village", "municipality", "hamlet", "locality"}
                    or not matches_state(address, state, state_name) or kind not in {"node", "way", "relation"}
                    or type(ref) is not int or ref <= 0 or not isinstance(name, str)
                    or not 0 < len(name) <= 150 or not isinstance(label, str) or not 0 < len(label) <= 480
                    or place_key(name) != place_key(query)):
                continue
            try:
                lon, lat = point((float(item["lon"]), float(item["lat"])))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            token = "osm:" + sha256(repr((state, self.config.search_url, kind, ref)).encode()).hexdigest()[:32]
            city = {"id": token, "name": name, "label": label, "state": state, "state_name": state_name,
                    "aliases": [], "context": address.get("county") or state_name, "historical_ids": [],
                    "latitude": lat, "longitude": lon, "source": f"{self.name} · {kind}/{ref}"}
            self.cities.put(token, city)
            results.append(city)
        self.city_queries.put(key, results)
        return results

    def request(self, query):
        payload = self.http.get(self.config.search_url + "/search",
                                {"q": query, "format": "jsonv2", "limit": 10, "countrycodes": "us",
                                 "addressdetails": 1, "accept-language": "en"})
        if not isinstance(payload, list) or len(payload) > 10:
            raise ProviderError("The place search provider returned invalid data.", 502)
        return payload

    def search(self, city, query):
        key = city["id"], as_label(query)
        cached = self.cache.get(key)
        if cached is not None:
            for place in cached:
                self.places.put((city["id"], place["id"]), place)
            return cached, True
        query = f'{query}, {city["name"]}, {city["state_name"]}, United States'
        payload = self.request(query)
        result = {}
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("address"), dict):
                continue
            address = item["address"]
            kind, ref, display = item.get("osm_type"), item.get("osm_id"), item.get("display_name")
            if (kind not in {"node", "way", "relation"} or type(ref) is not int or ref <= 0
                    or not isinstance(display, str) or not 0 < len(display) <= 480):
                continue
            try:
                longitude, latitude = point((float(item["lon"]), float(item["lat"])))
            except (KeyError, ValueError, TypeError, OverflowError):
                continue
            enough_context = city.get("latitude") is not None
            offset = distance((city["longitude"], city["latitude"]), (longitude, latitude)) if enough_context else 0
            exact = matches_admin(address, city)
            if not ((exact and (not city.get("ambiguous") or offset <= 18000)) or (
                    enough_context and offset <= 12000 and matches_state(address, city["state"], city["state_name"]))):
                continue
            # Retain actual provider locality context in the display label.
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 255:
                name = display.split(",", 1)[0].strip()[:255]
            if not name:
                continue
            source = f"{kind}/{ref}"
            token = sha256(repr((city["id"], self.config.search_url, source, longitude, latitude)).encode()).hexdigest()[:32]
            place = {"id": token, "name": name, "label": display, "latitude": latitude, "longitude": longitude,
                     "state": city["state"], "city": city["name"], "source_id": source, "source_name": self.name}
            result[token] = place
            self.places.put((city["id"], token), place)
        values = list(result.values())
        self.cache.put(key, values)
        return values, False
