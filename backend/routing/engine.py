"""Pilot graph, directed turn constraints and bounded route alternatives."""
from collections import defaultdict
from heapq import heappop, heappush
from time import monotonic
from typing import NamedTuple

from backend.routing.geo import bearing, distance
from backend.routing.rules import HORIZON_MINUTES, TripRules, blocked_barrier, edge_speed, relation_modes


class Edge(NamedTuple):
    start: int
    end: int
    way: int
    segment: int
    direction: int
    metres: float
    name: str
    speed: float


class RoutingLimit(Exception):
    pass


class Graph:
    def __init__(self, nodes, edges, tags, barriers, relations):
        self.nodes, self.edges, self.tags = nodes, edges, tags
        self.barriers = barriers
        self.out, self.ways = defaultdict(list), defaultdict(list)
        for index, edge in enumerate(edges):
            self.out[edge.start].append(index)
            self.ways[edge.way].append(index)
        self.rules, self.incomplete = compile_relations(self, relations)


def via_paths(graph, node, vias, to_ways, trail=(), previous=None):
    """Follow ordered via-way members through contiguous directed segments."""
    if not vias:
        yield from ((trail + (i,)) for i in graph.out[node] if graph.edges[i].way in to_ways)
        return
    if len(trail) >= 160:
        raise RoutingLimit
    if previous is not None:
        yield from via_paths(graph, node, vias[1:], to_ways, trail)
    for i in graph.out[node]:
        edge = graph.edges[i]
        if edge.way != vias[0]:
            continue
        if previous is not None:
            prior = graph.edges[previous]
            if edge.direction != prior.direction or edge.segment != prior.segment + prior.direction:
                continue
        yield from via_paths(graph, edge.end, vias, to_ways, trail + (i,), i)


def compile_relations(graph, relations):
    compiled = []
    withheld = 0
    for relation_id, members, tags in relations:
        from_edges = [i for m in members if m["role"] == "from" and m["type"] == "w" for i in graph.ways.get(m["id"], ())]
        if not from_edges:
            continue
        to_ways = {m["id"] for m in members if m["role"] == "to" and m["type"] == "w"}
        vias = [m for m in members if m["role"] == "via"]
        node_via = len(vias) == 1 and vias[0]["type"] == "n"
        way_via = bool(vias) and all(m["type"] == "w" for m in vias)
        paths, incomplete = [], []
        for i in from_edges:
            e = graph.edges[i]
            if node_via:
                if e.end != vias[0]["id"]:
                    continue
                outbound = tuple((j,) for j in graph.out[e.end] if graph.edges[j].way in to_ways)
            elif way_via:
                first = vias[0]["id"]
                if not any(graph.edges[j].way == first and j != i for j in graph.out[e.end]):
                    # The starting junction may have been cut out of this graph.
                    # With a known first via way, other internal junctions remain usable.
                    if first not in graph.ways:
                        incomplete.append(i)
                    continue
                try:
                    outbound = tuple(via_paths(graph, e.end, [m["id"] for m in vias], to_ways))
                except RoutingLimit:
                    outbound = ()
            else:
                outbound = ()
            if outbound:
                paths.extend((i,) + suffix for suffix in outbound)
            else:
                incomplete.append(i)
        if paths or incomplete:
            compiled.append((relation_id, tags, paths, tuple(set(incomplete))))
            withheld += bool(incomplete)
    return compiled, withheld


class Trip:
    def __init__(self, graph, departure):
        self.graph = graph
        rules = TripRules(departure)
        barriers = {node for node, tags in graph.barriers.items() if blocked_barrier(tags, rules)}
        speeds = {}
        self.seconds = []
        for edge in graph.edges:
            key = edge.way, edge.direction, edge.speed
            if key not in speeds:
                speeds[key] = edge_speed(graph.tags.get(edge.way, {}), edge.direction, edge.speed, rules)
            kph = speeds[key]
            self.seconds.append(edge.metres * 3.6 / kph if kph and edge.start not in barriers and edge.end not in barriers else 0)
        self.turns = defaultdict(list)
        self.closed = set()
        for relation_id, tags, paths, incomplete in graph.rules:
            for value in relation_modes(tags, rules):
                only = value in {"only_left_turn", "only_right_turn", "only_straight_on", "only_u_turn"}
                prohibited = value in {"no_left_turn", "no_right_turn", "no_straight_on", "no_u_turn",
                                       "no_entry", "no_exit", "no_right_turn_on_red"}
                if not (only or prohibited):
                    self.closed.update(path[0] for path in paths)
                    self.closed.update(incomplete)
                    continue
                self.closed.update(incomplete)
                for path in paths:
                    a, b = graph.edges[path[0]], graph.edges[path[-1]]
                    if len(path) == 2 and a.way == b.way:
                        reverse = a.start == b.end and a.segment == b.segment
                        if reverse != value.endswith("u_turn"):
                            continue
                    self.turns[path[0]].append(((relation_id, value), only, path[1:]))

    def advance(self, state, index):
        if index in self.closed or not self.seconds[index]:
            return None
        mandatory = set()
        continuing = set(self.turns.get(index, ()))
        satisfied = set()
        for group, only, suffix in state:
            if only:
                mandatory.add(group)
            if suffix[0] != index:
                continue
            if only:
                satisfied.add(group)
            elif len(suffix) == 1:
                return None
            if len(suffix) > 1:
                continuing.add((group, only, suffix[1:]))
        if mandatory - satisfied:
            return None
        return tuple(sorted(continuing))


def shortest(trip, origin, destination, deadline, *, state=(), excluded=(), banned_nodes=(), maximum=100_000):
    graph = trip.graph
    goal = graph.nodes[destination]
    start = origin, state
    queue = [(distance(graph.nodes[origin], goal), 0.0, start)]
    best, parent = {start: 0.0}, {}
    visits = 0
    while queue:
        _, cost, current = heappop(queue)
        if cost != best.get(current):
            continue
        visits += 1
        if visits > maximum or (visits % 128 == 1 and monotonic() > deadline):
            raise RoutingLimit
        node, state = current
        if node == destination:
            result = []
            while current != start:
                current, index = parent[current]
                result.append(index)
            return tuple(reversed(result))
        for index in graph.out[node]:
            edge = graph.edges[index]
            if index in excluded or edge.end in banned_nodes:
                continue
            next_state = trip.advance(state, index)
            if next_state is None:
                continue
            child = edge.end, next_state
            new_cost = cost + edge.metres
            if new_cost < best.get(child, float("inf")):
                best[child] = new_cost
                parent[child] = current, index
                heappush(queue, (new_cost + distance(graph.nodes[edge.end], goal), new_cost, child))
    return None


def alternatives(trip, origin, destination, deadline, *, spur_attempts=24):
    edges = trip.graph.edges
    primary = shortest(trip, origin, destination, deadline)
    if not primary:
        return [], False
    accepted = [primary]
    length = lambda path: sum(edges[i].metres for i in path)
    primary_length = length(primary)
    def signature(path):
        return {edges[i][2:4]: edges[i].metres for i in path}

    def diverse(candidate):
        segments = signature(candidate)
        return all(sum(value for key, value in signature(other).items() if key in segments)
                   <= .82 * min(length(candidate), length(other)) for other in accepted)

    # Bounded Yen spur search over representative points of each accepted route.
    remaining = spur_attempts
    candidates = {}
    limited = False
    for base in accepted:
        if len(accepted) == 3 or remaining <= 0:
            break
        points = min(len(base), max(1, remaining // (3 - len(accepted))))
        anchors = {min(len(base) - 1, i * len(base) // points) for i in range(points)}
        state, root_nodes = (), set()
        for pos, index in enumerate(base):
            node = edges[index].start
            if pos in anchors:
                remaining -= 1
                prefix = base[:pos]
                excluded = {other[pos] for other in accepted if other[:pos] == prefix and len(other) > pos}
                try:
                    suffix = shortest(trip, node, destination, deadline, state=state,
                                      excluded=excluded, banned_nodes=root_nodes, maximum=38_000)
                except RoutingLimit:
                    limited = True
                    break
                if suffix:
                    candidate = prefix + suffix
                    if len({edges[i].start for i in candidate}) == len(candidate):
                        candidates[candidate] = length(candidate)
            state = trip.advance(state, index)
            root_nodes.add(node)
        eligible = [(metres, path) for path, metres in candidates.items()
                    if metres <= max(1.85 * primary_length, primary_length + 500) and diverse(path)]
        if eligible:
            _, winner = min(eligible)
            accepted.append(winner)
        else:
            break
    return accepted, limited


def route_metrics(trip, path):
    graph = trip.graph
    edges = [graph.edges[i] for i in path]
    points = [graph.nodes[edges[0].start], *(graph.nodes[edge.end] for edge in edges)]
    cumul = [0.0]
    seconds = [0.0]
    maneuvers = [{"at_m": 0, "kind": "depart", "road": edges[0].name}]
    for i, (index, edge) in enumerate(zip(path, edges)):
        if i:
            old = edges[i - 1]
            from math import degrees, pi
            angle = degrees((bearing(points[i], points[i + 1]) - bearing(points[i - 1], points[i]) + pi) % (2 * pi) - pi)
            old_round = graph.tags.get(old.way, {}).get("junction") in {"roundabout", "circular"}
            roundabout = graph.tags.get(edge.way, {}).get("junction") in {"roundabout", "circular"}
            kind = ("enter roundabout" if roundabout else "exit roundabout") if old_round != roundabout else (
                "U-turn" if abs(angle) >= 155 else ("right" if angle > 28 else "left" if angle < -28 else "continue"))
            if old_round != roundabout or (not roundabout and (old.name != edge.name or abs(angle) >= 55)):
                maneuvers.append({"at_m": round(cumul[-1], 2), "kind": kind, "road": edge.name})
        cumul.append(cumul[-1] + edge.metres)
        seconds.append(seconds[-1] + trip.seconds[index])
    maneuvers.append({"at_m": round(cumul[-1], 2), "kind": "arrive", "road": edges[-1].name})
    return {"geometry": {"type": "LineString", "coordinates": points}, "distance_m": round(cumul[-1], 2),
            "duration_s": round(seconds[-1], 1), "cumulative_m": [round(v, 2) for v in cumul],
            "cumulative_s": [round(v, 2) for v in seconds], "maneuvers": maneuvers}
