"""Regression checks for narrowly targeted road recovery."""
import pytest

pytest.importorskip("shapefile")
pytest.importorskip("shapely")

from shapely.geometry import box

from scripts.resolve_citizen_road_gaps import (OSM_ROAD_SOURCE, Road, choose, corroborate, documented_approach,
                                             osm_eligible, overture_eligible)

LOCALITY = {"latitude": 40., "longitude": -80., "name": "Elm Hollow"}


def test_locality_association_uses_boundary_or_a_locally_anchored_component():
    coords = ((-80.000, 40.026), (-80.001, 40.026), (-80.002, 40.026))
    nearby = Road("Second Street", "S1400", "roads.zip", "1", coords)
    assert choose(LOCALITY, [nearby], None) == []

    inside = box(-80.003, 40.025, -79.999, 40.027)
    choices = choose(LOCALITY, [nearby], inside)
    assert {point["coordinate"] for point in choices} == set(coords)
    assert all(not point["nearby"] for point in choices)

    local_coords = ((-80.000, 40.001), (-80.001, 40.001), (-80.002, 40.001))
    local = Road("Second Street", "S1400", "roads.zip", "2", local_coords)
    choices = choose(LOCALITY, [local, nearby], None)
    assert {point["coordinate"] for point in choices} == set(local_coords)
    assert all(point["nearby"] for point in choices)

    mapped = Road("Forest Road", "unclassified", "osm.pbf", "w2/segment", local_coords, OSM_ROAD_SOURCE)
    outside_state = box(-79.9, 39.9, -79.8, 40.1)
    assert choose(LOCALITY, [mapped], None, [outside_state]) == []
    county = box(-80.1, 39.9, -79.9, 40.1)
    public_approach = {"osm_way": "w2/", "name": "Visitor access road", "anchor": local_coords[0],
                       "bounds": [-80.0015, 40.0005, -79.9995, 40.002]}
    published = documented_approach(LOCALITY, [mapped], public_approach, [county])
    assert {point["coordinate"] for point in published} == set(local_coords[:2])
    assert {point["name"] for point in published} == {"Visitor access road"}


def test_supplement_filters_nonpublic_and_seasonal_road_classes():
    assert osm_eligible({"highway": "residential"})
    assert not osm_eligible({"highway": "residential", "name": "Winter Trail"})
    assert not osm_eligible({"highway": "service", "motor_vehicle": "private"})
    assert not osm_eligible({"highway": "path", "motor_vehicle": "yes"})
    assert not osm_eligible({"highway": "track", "tracktype": "grade2"})
    assert osm_eligible({"highway": "track", "tracktype": "grade2", "motor_vehicle": "yes"})
    assert not osm_eligible({"highway": "tertiary", "access:conditional": "no @ winter"})

    segment = {"kind": "residential", "subclass": None, "name": "", "flags": None, "surface": None,
               "access": [{"access_type": "allowed", "when": {"recognized": ["as_private"]}, "between": None}]}
    assert not overture_eligible(segment)
    segment["access"] = [{"access_type": "denied", "when": {"mode": ["foot"]}, "between": None}]
    assert overture_eligible(segment)


def test_additional_census_class_requires_named_coincident_public_osm_segment():
    coords = ((-80.000, 40.001), (-80.001, 40.001), (-80.002, 40.001))
    frontage = Road("Elm Hollow Road", "S1640", "roads.zip", "1", coords, eligible=False)
    public = Road(frontage.name, "unclassified", "osm.pbf", "way/2", coords, OSM_ROAD_SOURCE)
    assert choose(LOCALITY, [frontage], None) == []
    actual, _ = corroborate([frontage, public])
    assert actual.eligible and actual.corroborated_by == "osm.pbf:way/2"
    private = Road(frontage.name, "service", "osm.pbf", "way/3", coords, OSM_ROAD_SOURCE, eligible=False)
    actual, _ = corroborate([frontage, private])
    assert not actual.eligible
