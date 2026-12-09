"""The generated contract and actual FastAPI serialization agree."""
from fastapi.exceptions import ResponseValidationError
from fastapi.testclient import TestClient
import pytest

from backend.api import citizen
from backend.main import create_app

CONTRACTS = (
    ("get", "/catalog/states", "CatalogStates"),
    ("get", "/catalog/cities", "CatalogCities"),
    ("get", "/catalog/locations", "CatalogLocations"),
    ("post", "/routes/compare", "RouteComparison"),
    ("get", "/routes/{route_id}/observations", "RouteObservations"),
    ("get", "/map/roads", "RoadGeometry"),
    ("get", "/ml/model", "ModelStatus"),
    ("post", "/ml/predict", "ModelPrediction"),
)


def test_openapi_describes_all_citizen_and_model_responses():
    schema = create_app().openapi()
    components = schema["components"]["schemas"]
    for method, url, model in CONTRACTS:
        response = schema["paths"]["/api/v1" + url][method]["responses"]["200"]
        assert response["content"]["application/json"]["schema"]["$ref"] == f"#/components/schemas/{model}"
        assert components[model]["additionalProperties"] is False
        assert set(components[model]["required"]) == set(components[model]["properties"])

    coordinates = components["GeoLineString"]["properties"]["coordinates"]["items"]["prefixItems"]
    assert [(point["minimum"], point["maximum"]) for point in coordinates] == [(-180, 180), (-90, 90)]
    road = components["RoadGeometry"]["properties"]["items"]["items"]["prefixItems"]
    assert [item.get("type") for item in road] == ["boolean", "array", None]
    history = components["ComparedRoute"]["properties"]["historical"]
    assert history["discriminator"]["propertyName"] == "status"
    assert set(history["discriminator"]["mapping"]) == {"matched", "zero", "partial", "unavailable"}
    probabilities = components["ModelPrediction"]["properties"]["raw_class_probabilities"]
    assert probabilities["minItems"] == probabilities["maxItems"] == 3
    assert all(item["minimum"] == 0 and item["maximum"] == 1 for item in probabilities["prefixItems"])


def test_documented_error_envelope_matches_runtime():
    application = create_app()
    schema = application.openapi()
    operations = schema["paths"]
    for method, path, statuses in (
        ("get", "/catalog/states", ("503",)),
        ("post", "/routes/compare", ("404", "409", "413", "422", "429", "503")),
        ("post", "/ml/predict", ("403", "413", "422", "429", "503")),
    ):
        for status in statuses:
            response = operations["/api/v1" + path][method]["responses"][status]
            error = response["content"]["application/json"]["schema"]
            assert error["$ref"] == "#/components/schemas/ApiError"
    keys = schema["components"]["schemas"]["ApiError"]["required"]
    with TestClient(application) as client:
        response = client.get("/api/v1/catalog/cities", params={"state": "invalid"})
    assert response.status_code == 422
    assert set(response.json()) == set(keys) == {"code", "message", "requestId"}
    assert response.json()["code"] == "invalid_request"


def test_citizen_runtime_validation_rejects_malformed_nested_coordinate(monkeypatch):
    place = {"id": 1, "name": "Test corner", "label": "Test corner", "latitude": 41.0, "longitude": -87.0,
             "road_latitude": 41.0, "road_longitude": -87.0, "snap_distance_m": 0.0, "source_id": "test"}
    route = {"id": "a" * 32, "color": "#1676c4", "geometry": {"type": "LineString",
             "coordinates": [(-87.0, 41.0), (-86.9, 41.1)]}, "distance_m": 100.0, "duration_s": 50.0,
             "cumulative_m": [0.0, 100.0], "cumulative_s": [0.0, 50.0],
             "maneuvers": [{"at_m": 0, "kind": "depart", "road": None}],
             "historical": {"status": "partial", "total": None, "counts": None, "percentages": None,
                            "per_km": None, "advisories": []}}
    payload = {"status": "available", "coverage": "partial", "bounds": (40.0, -88.0, 42.0, -86.0),
               "timezone": "America/Chicago", "departure": "2026-12-09T12:00:00-06:00",
               "origin": place, "destination": dict(place, id=2), "dataset_revision": 1,
               "corridor_m": 50, "routes": [route], "limitations": [],
               "timing_ms": {"graph": 1.0, "policy": 1.0, "routing": 1.0, "evidence": 1.0}}
    monkeypatch.setattr(citizen, "compare_routes", lambda request, query: payload)
    body = {"city_id": 1, "origin_id": 1, "destination_id": 2, "departure": "2026-12-09T12:00"}
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/routes/compare", json=body)
        assert response.status_code == 200
        assert response.json()["routes"][0]["geometry"]["coordinates"] == [[-87.0, 41.0], [-86.9, 41.1]]

        route["geometry"]["coordinates"][1] = (-86.9, "41.1")
        with pytest.raises(ResponseValidationError) as invalid:
            client.post("/api/v1/routes/compare", json=body)
        assert invalid.value.errors()[0]["loc"] == ("response", "routes", 0, "geometry", "coordinates", 1, 1)


def test_model_runtime_validation_rejects_unknown_status():
    application = create_app()
    with TestClient(application) as client:
        response = client.get("/api/v1/ml/model")
        assert response.status_code == 200
        assert response.json()["class_order"] == [1, 2, 3]
        application.state.inference.state = "unrecognized_status"
        with pytest.raises(ResponseValidationError) as invalid:
            client.get("/api/v1/ml/model")
        assert invalid.value.errors()[0]["loc"] == ("response", "verification_status")
    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/ml/model")
        assert response.status_code == 500
        assert "unrecognized_status" not in response.text
