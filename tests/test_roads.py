import pytest

from scripts.import_roads import connect_locations, directions, permitted, speed


@pytest.mark.parametrize("tags,expected", [
    ({"highway": "motorway"}, (1,)),
    ({"highway": "residential", "oneway": "-1"}, (-1,)),
    ({"highway": "residential", "junction": "roundabout"}, (1,)),
    ({"highway": "residential", "oneway": "no"}, (1, -1)),
    ({"highway": "residential", "oneway": "alternating"}, ()),
])
def test_road_directions(tags, expected):
    assert directions(tags) == expected


def test_road_permissions_speed_and_mutual_reachability():
    assert not permitted({"highway": "residential", "access": "private"})
    assert permitted({"highway": "residential", "access": "no", "motorcar": "yes"})
    assert speed({"maxspeed": "25 mph"}, 1) == pytest.approx(40.2336)
    assert speed({"maxspeed": "signals"}, 1) is None
    nodes = {1: (41.0, -87.0), 2: (41.001, -87.0), 3: (41.002, -87.0)}
    edges = [(1, 0, 1, 1, 2), (1, 0, -1, 2, 1), (1, 1, 1, 2, 3)]
    places = [(100 + node, f"Test place {node}", coord) for node, coord in nodes.items()]
    active, excluded = connect_locations(nodes, edges, places, set(nodes))
    assert [row[4] for row in active] == [1, 2]
    assert excluded[0]["osm_node"] == 103


def test_catalogue_flags_duplicate_and_uncertain_locations():
    from scripts.verify_catalogue import classify

    def candidate(key, name, lon, snap=10, boundary=500):
        return {"source_id": f"node/{key}", "name": name, "latitude": 34.05, "longitude": lon,
                "snap_distance_m": snap, "boundary_distance_m": boundary}

    recommended = candidate(1, "Metro Center", -118.25)
    same_name = candidate(2, "METRO-CENTER", -118.2501, snap=20)
    co_located = candidate(3, "Another label", -118.25, snap=15)
    farther_station = candidate(4, "Metro Center", -118.3)
    long_snap = candidate(5, "Library", -118.26, snap=110)
    near_edge = candidate(6, "Museum", -118.28, boundary=100)
    classify([recommended, same_name, co_located, farther_station, long_snap, near_edge])
    assert recommended["status"] == farther_station["status"] == "recommended"
    assert same_name["reason"] == co_located["reason"] == "Possible duplicate of node/1"
    assert long_snap["status"] == near_edge["status"] == "review"
