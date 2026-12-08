from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

import pytest

from backend.api.citizen import local_time
from backend.routing.engine import Edge, Graph, RoutingLimit, Trip, alternatives, route_metrics, shortest
from backend.routing.geo import distance
from backend.routing.rules import TripRules, blocked_barrier, edge_speed

POINTS = {1: (0, 0), 2: (.001, 0), 3: (.002, 0), 4: (.001, .001),
          5: (.003, 0), 6: (.002, .001), 7: (.004, 0)}
ZONE = ZoneInfo("America/Chicago")
NOON = datetime(2026, 12, 9, 12, tzinfo=ZONE)


def graph(spec, relations=(), tags=None, barriers=None):
    edges = [Edge(a, b, way, segment, direction, distance(POINTS[a], POINTS[b]), f"Way {way}", 36)
             for a, b, way, segment, direction in spec]
    return Graph(POINTS, edges, tags or {}, barriers or {}, relations)


def relation(mode, start, via, end, **tags):
    return (1, [{"role": "from", "type": "w", "id": start},
                *[{"role": "via", "type": kind, "id": target} for kind, target in via],
                {"role": "to", "type": "w", "id": end}], {"restriction": mode, **tags})


def test_shortest_distance_unique_alternatives_and_direction():
    g = graph([(1, 2, 11, 0, 1), (2, 3, 22, 0, 1), (1, 4, 33, 0, 1), (4, 3, 44, 0, 1)])
    trip = Trip(g, NOON)
    paths, limited = alternatives(trip, 1, 3, monotonic() + 1)
    assert paths == [(0, 1), (2, 3)] and not limited
    primary = route_metrics(trip, paths[0])
    assert primary["distance_m"] == pytest.approx(222.39, abs=.01)
    assert primary["duration_s"] == pytest.approx(22.2)
    assert primary["geometry"]["coordinates"] == [POINTS[i] for i in (1, 2, 3)]
    assert shortest(trip, 3, 1, monotonic() + 1) is None
    with pytest.raises(RoutingLimit):
        shortest(trip, 1, 3, monotonic() - 1)


@pytest.mark.parametrize("mode,expected", [("no_left_turn", (0, 2, 3)), ("only_left_turn", (0, 1))])
def test_prohibited_and_mandatory_node_turn(mode, expected):
    g = graph([(1, 2, 11, 0, 1), (2, 3, 22, 0, 1), (2, 4, 33, 0, 1), (4, 3, 44, 0, 1)],
              [relation(mode, 11, [("n", 2)], 22)])
    assert shortest(Trip(g, NOON), 1, 3, monotonic() + 1) == expected


@pytest.mark.parametrize("mode,expected", [("no_straight_on", (0, 1, 2, 4, 5)), ("only_straight_on", (0, 1, 2, 3))])
def test_ordered_via_ways(mode, expected):
    g = graph([(1, 2, 11, 0, 1), (2, 3, 22, 0, 1), (3, 5, 33, 0, 1), (5, 7, 44, 0, 1),
               (5, 6, 55, 0, 1), (6, 7, 66, 0, 1)], [relation(mode, 11, [("w", 22), ("w", 33)], 44)])
    assert shortest(Trip(g, NOON), 1, 7, monotonic() + 1) == expected


def test_uturn_and_mode_exceptions():
    edges = [(1, 2, 11, 0, 1), (2, 1, 11, 0, -1), (2, 3, 11, 1, 1)]
    trip = Trip(graph(edges, [relation("no_u_turn", 11, [("n", 2)], 11)]), NOON)
    first = trip.advance((), 0)
    assert trip.advance(first, 1) is None
    assert trip.advance(first, 2) is not None
    exempt = Trip(graph(edges, [relation("no_u_turn", 11, [("n", 2)], 11, **{"except": "motorcar"})]), NOON)
    assert exempt.advance(exempt.advance((), 0), 1) is not None


@pytest.mark.parametrize("mode,target", [("unrecognized_turn", 22), ("only_left_turn", 7777)])
def test_unknown_rules_and_clipped_members_withhold_incoming_approach(mode, target):
    g = graph([(1, 2, 11, 0, 1), (2, 3, 22, 0, 1)],
              [relation(mode, 11, [("n", 2)], target)])
    assert shortest(Trip(g, NOON), 1, 3, monotonic() + 1) is None


def test_access_direction_speed_barriers_and_time():
    morning = TripRules(NOON.replace(hour=8))
    midday = TripRules(NOON)
    value = {"motor_vehicle:conditional": "no @ (Mo-Fr 07:00-09:00)"}
    assert edge_speed(value, 1, 35, morning) is None
    assert edge_speed(value, 1, 35, midday) == 35
    assert edge_speed({"oneway:conditional": "yes @ (Mo-Fr 07:00-09:00)"}, -1, 35, morning) is None
    assert edge_speed({"oneway": "yes"}, -1, 35, midday) is None
    assert edge_speed({"junction": "roundabout"}, -1, 30, midday) is None
    assert edge_speed({"maxspeed:motorcar:conditional": "10 mph @ children_present"}, 1, 35, midday) == pytest.approx(16.09344)
    assert edge_speed({"motorcar:backward": "private"}, -1, 30, midday) is None
    assert blocked_barrier({"barrier": "bollard"}, midday)
    assert blocked_barrier({"barrier": "gate"}, midday)
    assert not blocked_barrier({"barrier": "gate", "motorcar": "yes"}, midday)
    g = graph([(1, 2, 11, 0, 1), (2, 3, 22, 0, 1)], barriers={2: {"barrier": "bollard"}})
    assert shortest(Trip(g, NOON), 1, 3, monotonic() + 1) is None


def test_local_time_requires_offset_for_ambiguous_transition():
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        local_time("2026-11-01T01:30", "America/Chicago")
    assert local_time("2026-11-01T01:30-06:00", "America/Chicago").fold == 1
