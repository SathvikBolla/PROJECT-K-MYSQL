"""Deterministic provider contracts and actual MySQL integration."""
from copy import deepcopy
from dataclasses import replace
from math import nan

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.config import Settings
from backend.database.connection import transaction
from backend.main import create_app
from backend.routing.evidence import analysis_windows, route_evidence
from backend.routing.geo import distance
from backend.routing.provider_config import ProviderConfig
from backend.routing.providers import OSRM, PlaceSearch, ProviderError, normalize_routes
from test_government import chicago, comparison, demo_settings

OSRM_CONFIG = ProviderConfig(osrm_url="http://127.0.0.1:49001", search_url="http://127.0.0.1:49001",
                             pace_seconds=0)
ORIGIN, DESTINATION = (-122.3935, 37.7951), (-122.4186, 37.7792)
CITY = {"id": 123, "state": "CA", "name": "San Francisco", "state_name": "California"}


def route(points, duration=210.0):
    return {"distance": sum(distance(a, b) for a, b in zip(points, points[1:])), "duration": duration,
            "geometry": {"type": "LineString", "coordinates": points},
            "legs": [{"steps": [
                {"name": "Market Street", "duration": duration * .4,
                 "maneuver": {"type": "depart", "location": points[0]}},
                {"name": "Hyde Street", "duration": duration * .6,
                 "maneuver": {"type": "turn", "modifier": "left", "location": points[1]}},
                {"name": "Hyde Street", "duration": 0,
                 "maneuver": {"type": "arrive", "location": points[-1]}},
            ]}]}


def payload(start=ORIGIN, end=DESTINATION):
    return {"code": "Ok", "waypoints": [{"location": start}, {"location": end}],
            "routes": [route([start, (start[0], end[1]), end]),
                       route([start, (end[0], start[1]), end], 300.0)]}


def location(point, title, osm_id, *, city="San Francisco", state="CA"):
    return {"name": title, "display_name": f"{title}, {city}", "lat": str(point[1]), "lon": str(point[0]),
            "osm_type": "node", "osm_id": osm_id,
            "address": {"city": city, "ISO3166-2-lvl4": f"US-{state}", "country_code": "us"}}


def test_provider_parameters_full_geometry_stable_ids_and_cache():
    calls = []

    def responder(request):
        calls.append(request)
        return httpx.Response(200, json=payload())

    provider = OSRM(OSRM_CONFIG, transport=httpx.MockTransport(responder))
    (first, points), cached = provider.route((ORIGIN, DESTINATION))
    (again, _), second_cached = provider.route((ORIGIN, DESTINATION))
    assert next(iter(calls)).url.path.startswith("/route/v1/driving/")
    assert calls[0].url.params["alternatives"] == "2"
    assert dict(calls[0].url.params)["steps"] == "true"
    assert [calls[0].url.params[key] for key in ("geometries", "overview")] == ["geojson", "full"]
    assert "ProjectK/" in calls[0].headers["User-Agent"]
    assert first == again and not cached and second_cached and len(calls) == 1
    assert points == [ORIGIN, DESTINATION]
    assert len(first) == 2 and len({record["id"] for record in first}) == 2
    assert first[0]["geometry"]["coordinates"] == payload()["routes"][0]["geometry"]["coordinates"]
    assert first[0]["maneuvers"][1]["road"] == "Hyde Street"
    assert first[0]["cumulative_s"] == pytest.approx([0, 84, 210])
    normalized, _ = normalize_routes(payload(), (ORIGIN, DESTINATION), "a different provider")
    assert normalized[0]["id"] != first[0]["id"]


@pytest.mark.parametrize("case", ["one", "no_route", "duplicate"])
def test_route_count_and_no_route(case):
    data = payload()
    if case == "one":
        data["routes"] = data["routes"][:1]
    elif case == "duplicate":
        data["routes"] = [data["routes"][0], deepcopy(data["routes"][0])]
    else:
        data = {"code": "NoRoute"}
    status = 400 if case == "no_route" else 200
    provider = OSRM(OSRM_CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(status, json=data)))
    (routes, _), _ = provider.route((ORIGIN, DESTINATION))
    assert len(routes) == (0 if case == "no_route" else 1)


@pytest.mark.parametrize("case", ["nan", "bad_metrics", "bad_snap", "bad_step", "redirect", "outage", "timeout", "rate"])
def test_invalid_or_unavailable_provider(case):
    def responder(request):
        if case == "timeout":
            raise httpx.ReadTimeout("fixture")
        if case == "rate":
            return httpx.Response(429, headers={"Retry-After": "20"})
        if case == "redirect":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:33306/"})
        if case == "outage":
            return httpx.Response(503)
        data = payload()
        if case == "nan":
            data["routes"][0]["geometry"]["coordinates"][1] = (nan, 1)
        elif case == "bad_metrics":
            data["routes"][0]["duration"] = -1
        elif case == "bad_snap":
            data["waypoints"][0]["location"] = (-121.0, 37.0)
        else:
            data["routes"][0]["legs"][0]["steps"][1]["maneuver"]["location"] = (-122.5, 37.8)
        import json
        return httpx.Response(200, content=json.dumps(data))

    provider = OSRM(OSRM_CONFIG, transport=httpx.MockTransport(responder))
    with pytest.raises(ProviderError) as failure:
        provider.route((ORIGIN, DESTINATION))
    assert failure.value.status == {"outage": 503, "redirect": 503, "timeout": 504, "rate": 429, "bad_snap": 422}.get(case, 502)
    if case == "rate":
        with pytest.raises(ProviderError, match="paced"):
            provider.route((DESTINATION, ORIGIN))


def test_pace_and_pending_limit(monkeypatch):
    now = 42
    monkeypatch.setattr("backend.routing.providers.monotonic", lambda: now)
    provider = OSRM(replace(OSRM_CONFIG, pace_seconds=1), transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={"code": "NoRoute"})))
    provider.route((ORIGIN, DESTINATION))
    with pytest.raises(ProviderError, match="paced"):
        provider.route((DESTINATION, ORIGIN))
    now += 1
    assert provider.http.slots.acquire(blocking=False)
    with pytest.raises(ProviderError, match="queue"):
        provider.route((DESTINATION, ORIGIN))
    provider.http.slots.release()
    assert provider.route((DESTINATION, ORIGIN))[0][0] == []


def test_explicit_place_search_checks_city_state_and_source():
    def responder(request):
        assert request.url.params["q"] == "Ferry Terminal, San Francisco, California, United States"
        assert request.url.params["countrycodes"] == "us"
        return httpx.Response(200, json=[
            location(ORIGIN, "Ferry Terminal", 10), location(ORIGIN, "Wrong city", 11, city="Oakland"),
            location(ORIGIN, "Wrong state", 12, state="NY"), {"address": {"country_code": "us"}},
        ])

    search = PlaceSearch(OSRM_CONFIG, transport=httpx.MockTransport(responder))
    places, cached = search.search(CITY, "Ferry Terminal")
    assert not cached and len(places) == 1 and places[0]["source_id"] == "node/10"
    assert search.search(CITY, "Ferry Terminal") == (places, True)
    assert search.places.get((CITY["id"] + 1, places[0]["id"])) is None


def test_nonpilot_http_route_schema_and_native_outage_fallback(demo_settings):
    settings = replace(demo_settings, providers=OSRM_CONFIG)
    app = create_app(settings)
    app.state.online.osrm = OSRM(OSRM_CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload())))
    app.state.online.search = PlaceSearch(OSRM_CONFIG, transport=httpx.MockTransport(
        lambda req: httpx.Response(200, json=[location(ORIGIN, "Ferry Terminal", 1)]
                                  if "Ferry" in req.url.params["q"] else [location(DESTINATION, "City Hall", 2)])))
    with TestClient(app) as client:
        cities = client.get("/api/v1/catalog/cities", params={"state": "CA", "limit": 250}).json()
        with transaction(settings) as db:
            db.execute("SELECT id FROM cities WHERE name='San Francisco' AND state_code='CA'")
            city_id = db.fetchone()["id"]
        assert cities["items"]
        assert client.get("/api/v1/catalog/locations", params={"city_id": city_id}).json()["routing"] == "unavailable"
        place_ids = [client.get("/api/v1/routing/places", params={"city_id": city_id, "q": name}).json()["items"][0]["id"]
                     for name in ("Ferry Terminal", "City Hall")]
        body = {"city_id": city_id, "origin_id": place_ids[0], "destination_id": place_ids[1]}
        result = client.post("/api/v1/routing/compare", json=body)
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["provider"] == "osrm" and not data["departure_sensitive"] and len(data["routes"]) == 2
        for record in data["routes"]:
            assert record["historical"]["total"] == sum(record["historical"]["counts"].values())
        assert client.post("/api/v1/routing/compare", json=body).json()["provider_cached"]
        assert client.post("/api/v1/routing/compare", json={**body, "city_id": chicago(settings)}).status_code == 422

        app.state.online.osrm = OSRM(OSRM_CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(503)))
        assert client.post("/api/v1/routing/compare", json=body).status_code == 503
        city = chicago(settings)
        _, places = comparison(client, city)
        fallback = client.post("/api/v1/routing/compare", json={"city_id": city,
            "origin_id": places["North/Clybourn"]["id"], "destination_id": places["Quincy"]["id"],
            "departure": "2026-12-09T12:00"})
        assert fallback.status_code == 200, fallback.text
        assert fallback.json()["provider"] == "native" and fallback.json()["fallback_reason"]


def test_long_corridor_keeps_along_distance_and_deduplicates():
    points = [(-112.0 + i / 10000, 33.0) for i in range(1500)]
    windows = list(analysis_windows(points))
    assert len(windows) > 1 and windows[-1][1]

    class Cursor:
        def execute(self, sql, parameters):
            self.box = parameters
        def fetchall(self):
            lon = points[128][0]
            if self.box[2] <= lon <= self.box[3]:
                return [{"id": 1, "longitude": lon, "latitude": 33.0, "occurred_at": None}]
            return []

    status, matches = route_evidence(Cursor(), points)
    assert status == "matched" and len(matches) == 1
    expected = sum(distance(a, b) for a, b in zip(points[:128], points[1:129]))
    assert matches[0]["along_m"] == pytest.approx(expected, abs=.01)
    assert route_evidence(Cursor(), [(-112.0, 33.0), (-120.0, 33.0)]) == ("partial", [])
