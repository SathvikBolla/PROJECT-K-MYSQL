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
