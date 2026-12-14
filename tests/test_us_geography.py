"""Read-only MySQL catalogue and provider-independent Citizen eligibility checks."""
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest
from pymysql import OperationalError

from backend.api import online_routing as online
from backend.config import Settings
from backend.database.connection import transaction
from backend.main import create_app
from backend.routing.geography import HISTORY_SOURCE, ROAD_SOURCE, US_STATES, cities, context
from backend.routing.provider_config import ProviderConfig
from backend.routing.providers import MAX_SNAP_M
from test_online_routing import location, payload

API = "/api/v1/routing"
MEDORA = "place:3851900"
MEDORA_ROADS = ((-103.52407, 46.91391), (-103.51898, 46.91462))


def test_complete_mysql_catalogue_reaches_online_provider(monkeypatch):
    settings = Settings.from_env()
    with transaction(settings) as db:
        db.execute("SELECT code FROM citizen_geography_states")
        assert {row["code"] for row in db.fetchall()} == US_STATES
        db.execute("SELECT id,state_code,latitude,longitude FROM citizen_geographies ORDER BY id")
        authority = {row["id"]: row for row in db.fetchall()}
        assert len(authority) == 183321
        db.execute("""SELECT COUNT(*) AS n, COUNT(DISTINCT COALESCE(l.city_id,c.id)) AS preserved
                      FROM cities c LEFT JOIN citizen_geography_links l ON l.city_id=c.id""")
        assert db.fetchone() == {"n": 9265, "preserved": 9265}
        db.execute("SELECT COUNT(*) AS n FROM citizen_geography_links")
        assert db.fetchone()["n"] == 9098
        for code in US_STATES:
            options = cities(db, code)
            assert len({row["id"] for row in options}) == len(options)
            assert len({row["label"] for row in options}) == len(options)
            assert {row["id"] for row in options if row["id"] in authority} == {
                row["id"] for row in authority.values() if row["state_code"] == code}
        assert context(db, MEDORA)["historical_ids"] == []
        assert context(db, "place:2360545")["state"] == "ME"
        assert context(db, "place:4159000")["state"] == "OR"
        assert context(db, "place:0644000")["historical_ids"]

    providers = online.OnlineRouting(ProviderConfig(osrm_url="http://127.0.0.1:49001"))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        settings=settings, citizen=SimpleNamespace(slots=SimpleNamespace(acquire=lambda **_: True, release=lambda: None)),
        online=providers,
    )))
    count = 0

    def empty_route(endpoints):
        nonlocal count
        count += 1
        return providers.osrm, ([], endpoints), False

    def selected_city(_db, _providers, city_id):
        row = authority[city_id]
        return {"id": city_id, "state": row["state_code"], "name": "Eligibility fixture"}

    # The catalogue above comes from MySQL. Use in-process boundary fixtures for
    # all entries to avoid repeated database transactions or public requests.
    monkeypatch.setattr(online, "transaction", lambda _: nullcontext(None))
    monkeypatch.setattr(online, "read_snapshot", lambda _: None)
    monkeypatch.setattr(online, "current_revision", lambda _: 1)
    monkeypatch.setattr(online, "context_for", selected_city)
    monkeypatch.setattr(providers, "route", empty_route)
    for key, row in authority.items():
        assert -85 < row["latitude"] < 85 and abs(row["longitude"]) < 180
        lat = row["latitude"]
        lon = row["longitude"]
        query = online.JourneyQuery(geography_id=key,
            origin=online.MapChoice(kind="map", latitude=lat, longitude=lon),
            destination=online.MapChoice(kind="map", latitude=lat + .001, longitude=lon))
        assert online.journey(request, query)["status"] == "no_route"
    assert count == len(authority)


def body(start, end, city=MEDORA):
    return {"geography_id": city, "origin": {"kind": "map", "longitude": start[0], "latitude": start[1]},
            "destination": {"kind": "map", "longitude": end[0], "latitude": end[1]}}


@pytest.fixture
def app_client():
    settings = replace(Settings.from_env(), providers=ProviderConfig(
        osrm_url="http://127.0.0.1:49001", osrm_fallback_url="http://localhost:49002",
        search_url="http://127.0.0.1:49001", pace_seconds=0))
    app = create_app(settings)
    with TestClient(app) as client:
        yield app.state.online, client


def test_rural_map_pair_and_zero_evidence_use_no_saved_locations(app_client):
    providers, client = app_client
    result = client.get(f"{API}/geography/locations", params={"geography_id": MEDORA})
    assert result.status_code == 200 and result.json()["offline_map_city_id"] is None
    assert result.json()["total"] >= 10
    assert {item["source_name"] for item in result.json()["items"]} == {ROAD_SOURCE}
    assert client.get(f"{API}/geography/locations", params={"geography_id": MEDORA, "historical": True}).json()["items"] == []
    providers.osrm.http.transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload(*MEDORA_ROADS)))
    response = client.post(f"{API}/journey", json=body(*MEDORA_ROADS))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provider"] == "osrm" and len(result["routes"]) == 2 and result["corridor_m"] == 50
    assert result["origin"]["source_name"] == "Map selection"
    assert all(route["historical"]["status"] == "zero" and route["historical"]["total"] == 0 for route in result["routes"])


def test_roads_survive_evidence_outage_and_route_provider_can_fail_over(app_client, monkeypatch):
    providers, client = app_client
    monkeypatch.setattr(online, "evaluate", lambda *_: (_ for _ in ()).throw(OperationalError("fixture")))
    providers.osrm.http.transport = httpx.MockTransport(lambda _: httpx.Response(503))
    providers.secondary.http.transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload(*MEDORA_ROADS)))
    response = client.post(f"{API}/journey", json=body(*MEDORA_ROADS))
    assert response.status_code == 200, response.text
    routes = response.json()["routes"]
    assert len(routes) == 2 and all(route["historical"]["status"] == "unavailable"
                                   and route["historical"]["total"] is None for route in routes)


def test_place_search_city_lookup_reference_labels_and_endpoint_validation(app_client):
    providers, client = app_client
    city = location(MEDORA_ROADS[0], "Sampleville", 41, city="Sampleville", state="ND")
    city["addresstype"] = "village"
    wrong_state = location(MEDORA_ROADS[0], "Sampleville", 42, city="Sampleville", state="SD")
    wrong_state["addresstype"] = "village"
    providers.search.http.transport = httpx.MockTransport(lambda _: httpx.Response(200, json=[city, wrong_state]))
    result = client.get(f"{API}/geography/find-city", params={"state": "ND", "q": "Sampleville"})
    assert result.status_code == 200, result.text
    row, = result.json()
    assert row["name"] == "Sampleville" and row["id"].startswith("osm:")
    dynamic = client.get(f"{API}/geography/locations", params={"geography_id": row["id"]}).json()
    assert dynamic["items"] and all(item["source_name"] == ROAD_SOURCE for item in dynamic["items"])
    chicago = client.get(f"{API}/geography/locations", params={"geography_id": "place:1714000", "historical": True}).json()
    assert chicago["items"] and all(item["name"].startswith("Historical reference point")
                                    and item["source_name"] == HISTORY_SOURCE for item in chicago["items"])
    request = body(*MEDORA_ROADS)
    request["origin"] = {"kind": "place", "id": chicago["items"][0]["id"]}
    assert client.post(f"{API}/journey", json=request).status_code == 422
    request["origin"] = {"kind": "map", "latitude": 95, "longitude": -100}
    assert client.post(f"{API}/journey", json=request).status_code == 422


def test_large_snap_and_outage_remain_distinct_from_no_route(app_client):
    providers, client = app_client
    def responder(_):
        unsafe = (MEDORA_ROADS[0][0] + (MAX_SNAP_M + 50) / 60_000, MEDORA_ROADS[0][1])
        return httpx.Response(200, json=payload(unsafe, MEDORA_ROADS[1]))
    providers.osrm.http.transport = httpx.MockTransport(responder)
    providers.secondary.http.transport = httpx.MockTransport(lambda _: httpx.Response(503))
    response = client.post(f"{API}/journey", json=body(*MEDORA_ROADS))
    assert response.status_code == 422 and "closer to an accessible road" in response.json()["message"]
    providers.osrm.http.transport = httpx.MockTransport(lambda _: httpx.Response(503))
    response = client.post(f"{API}/journey", json=body(*MEDORA_ROADS))
    assert response.status_code == 503 and "temporarily unavailable" in response.json()["message"]
    providers.osrm.http.transport = httpx.MockTransport(lambda _: httpx.Response(400, json={"code": "NoRoute"}))
    response = client.post(f"{API}/journey", json=body(*MEDORA_ROADS))
    assert response.status_code == 200 and response.json()["status"] == "no_route"


def test_automatic_locations_are_durable_exact_scoped_and_paginated(app_client):
    providers, client = app_client
    endpoint = f"{API}/geography/locations"
    city = "place:4159000"
    data = client.get(endpoint, params={"geography_id": city}).json()
    assert data["total"] >= 12 and data["offline_map_city_id"] is None
    historical = [item for item in data["items"] if item["source_name"] == HISTORY_SOURCE]
    assert historical and all(item["name"].startswith("Historical reference point") for item in historical)
    assert len({(item["latitude"], item["longitude"]) for item in data["items"]}) == len(data["items"])
    first, second = [client.get(endpoint, params={"geography_id": city, "limit": 4, "offset": offset}).json()
                     for offset in (0, 4)]
    assert first["next_offset"] == 4 and second["items"] == data["items"][4:8]

    first_point = historical[0]
    next_point = next(item for item in data["items"] if item["source_name"] == ROAD_SOURCE)
    start = first_point["longitude"], first_point["latitude"]
    end = next_point["longitude"], next_point["latitude"]
    with transaction(Settings.from_env()) as db:
        db.execute("""SELECT COUNT(*) AS n FROM accidents a JOIN citizen_geography_links c ON c.city_id=a.city_id
                      WHERE c.geography_id=%s AND a.origin='historical' AND a.longitude=%s AND a.latitude=%s""",
                   (city, *start))
        assert db.fetchone()["n"] >= 1
    called = []
    def respond(request):
        called.append(request.url.path)
        return httpx.Response(200, json=payload(start, end))
    providers.osrm.http.transport = httpx.MockTransport(respond)
    journey = {"geography_id": city, "origin": {"kind": "place", "id": first_point["id"]},
               "destination": {"kind": "place", "id": next_point["id"]}}
    response = client.post(f"{API}/journey", json=journey)
    assert response.is_success, response.text
    assert called == [f"/route/v1/driving/{start[0]},{start[1]};{end[0]},{end[1]}"]
    assert response.json()["origin"]["latitude"] == start[1]
    assert response.json()["origin"]["longitude"] == start[0]
    wrong_city = client.post(f"{API}/journey", json=dict(journey, geography_id=MEDORA))
    assert wrong_city.status_code == 422
