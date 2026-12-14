"""Selectively inspect and supplement the baseline Citizen road-choice gaps."""
from argparse import ArgumentParser
from collections import defaultdict
from dataclasses import dataclass
from dataclasses import replace
from hashlib import sha256
from itertools import groupby
import json
from math import cos, radians
import os
from pathlib import Path
import re

import shapefile
from shapely import STRtree
from shapely.geometry import LineString, Point, box, shape

from backend.config import ROOT
from backend.database.connection import transaction
from backend.routing.geo import distance, project
from backend.routing.geography import OSM_ROAD_SOURCE, ROAD_SOURCE, place_key
from scripts.bootstrap_database import local_settings
from scripts.import_citizen_roads import MAX_CHOICES, NEAR_M, ROAD_TYPES, catalogue_boundaries, digest
from scripts.migrate import migrate
from scripts.setup_government_demo import DEMO_DB

SEARCH_M = 6_500
MAX_NEARBY_M = 3_500
MAX_WITHIN_BOUNDARY_M = 6_000
ANCHOR_M = 500
NAMED_ANCHOR_M = 1_500
MIN_SEPARATION_M = 45
MAX_NEW_CHOICES = 10
PUBLIC_OSM_CLASSES = {"primary", "secondary", "tertiary", "unclassified", "residential", "living_street"}
PUBLIC_ACCESS = {"yes", "permissive", "designated"}
OSM_CENSUS_CONFIRMATION = {"S1100": {"primary"}, "S1500": {"track"},
                           "S1640": {"residential", "service", "unclassified"}, "S1730": {"service"}}
ROAD_SUFFIXES = {"road", "rd", "street", "st", "avenue", "ave", "drive", "dr",
                 "highway", "hwy", "lane", "ln", "trail", "access", "route", "loop"}


@dataclass(frozen=True)
class Road:
    name: str
    code: str
    archived_as: str
    feature: str
    vertices: tuple
    source: str = ROAD_SOURCE
    eligible: bool = True
    topology: tuple = ()
    corroborated_by: str = ""


def window(lon, lat):
    dy = SEARCH_M / 110_500
    dx = dy / max(.05, cos(radians(lat)))
    return box(lon - dx, lat - dy, lon + dx, lat + dy)


def state_groups(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["latitude"] is not None:
            groups[row["state"]].append(row)
    return groups


def matching_name(place, road):
    words = road.casefold().split()
    while words and words[-1].strip(".") in ROAD_SUFFIXES:
        words.pop()
    return bool(words) and place_key(" ".join(words)) == place_key(place)


def read_census(directory, groups, results, sources):
    counties_path = directory / "boundaries/cb_2025_us_county_500k.zip"
    sources[counties_path.name] = digest(counties_path)
    print("Selecting cached county archives", flush=True)
    groups_by_fips = {}
    archives = defaultdict(dict)
    locality_counties = defaultdict(list)
    with shapefile.Reader(str(counties_path)) as counties:
        for row in counties.iterShapeRecords():
            fields = row.record.as_dict()
            state = fields["STUSPS"]
            if state not in groups:
                continue
            groups_by_fips[state] = fields["STATEFP"]
            boundary = shape(row.shape.__geo_interface__)
            for locality in groups[state]:
                bounds = locality["window"]
                if boundary.intersects(bounds):
                    archives[directory / "roads" / f'tl_2025_{fields["GEOID"]}_roads.zip'][locality["id"]] = bounds
                    locality_counties[locality["id"]].append(boundary)
    for state, group in groups.items():
        fips = groups_by_fips[state]
        archives[directory / "prisecroads" / f"tl_2025_{fips}_prisecroads.zip"] = {
            row["id"]: row["window"] for row in group}
    for index, (path, targets) in enumerate(sorted(archives.items()), 1):
        sources[path.name] = digest(path)
        ids = list(targets)
        tree = STRtree(list(targets.values()))
        extent = tree.geometries
        bbox = [min(part.bounds[0] for part in extent), min(part.bounds[1] for part in extent),
                max(part.bounds[2] for part in extent), max(part.bounds[3] for part in extent)]
        with shapefile.Reader(str(path), encodingErrors="replace") as roads:
            for row in roads.iterShapeRecords(fields=["LINEARID", "FULLNAME", "MTFCC"], bbox=bbox):
                feature, name, code = row.record
                if not feature or not code.startswith("S"):
                    continue
                raw = row.shape
                starts = [*raw.parts, len(raw.points)]
                for start, end in zip(starts, starts[1:]):
                    if end - start < 2:
                        continue
                    coords = tuple(raw.points[start:end])
                    vertices = LineString(coords)
                    for target in tree.query(vertices, predicate="intersects"):
                        results[ids[target]].append(
                            Road(name.strip(), code, path.name, feature, coords, eligible=code in ROAD_TYPES))
        if index % 40 == 0 or index == len(archives):
            print(f"Scanned {index}/{len(archives)} cached Census archives", flush=True)
    return locality_counties


def osm_access(tags):
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if key in tags:
            return tags[key]
    return None


def osm_eligible(tags):
    access = osm_access(tags)
    if access is not None and access not in PUBLIC_ACCESS:
        return False
    if any(key in tags for key in ("motorcar:conditional", "motor_vehicle:conditional",
                                    "vehicle:conditional", "access:conditional", "seasonal", "winter_road")):
        return False
    if tags.get("area") == "yes" or tags.get("ice_road") == "yes" or tags.get("motorroad") == "yes":
        return False
    if tags.get("surface") in {"wood", "ice", "snow", "sand"} or tags.get("smoothness") in {
            "very_bad", "horrible", "very_horrible", "impassable"}:
        return False
    if re.search(r"\b(?:airport|airstrip|runway|winter trail|ice road|haul road)\b", tags.get("name", ""), re.I):
        return False
    kind = tags.get("highway")
    if kind in PUBLIC_OSM_CLASSES:
        return True
    if access in PUBLIC_ACCESS and kind == "service":
        return tags.get("service") not in {"parking_aisle", "driveway", "emergency_access", "drive-through"}
    return access in PUBLIC_ACCESS and kind == "track" and tags.get("tracktype") in {"grade1", "grade2"}


def read_osm(path, targets, results, sources, snapshot):
    import osmium

    tree = STRtree([row["window"] for row in targets])
    source = snapshot
    sources[source] = digest(path)

    class Handler(osmium.SimpleHandler):
        blocked_nodes = set()

        def node(self, node):
            if node.tags.get("barrier") and osm_access(node.tags) not in PUBLIC_ACCESS:
                self.blocked_nodes.add(node.id)

        def way(self, way):
            kind = way.tags.get("highway")
            if not kind:
                return
            nodes = [(node.lon, node.lat) for node in way.nodes if node.location.valid()]
            if len(nodes) < 2 or len(nodes) != len(way.nodes):
                return
            line = LineString(nodes)
            hits = tree.query(line, predicate="intersects")
            if not len(hits):
                return
            tags = dict(way.tags)
            pieces = [[]]
            for node, coord in zip(way.nodes, nodes, strict=True):
                if node.ref in self.blocked_nodes:
                    pieces.append([])
                else:
                    pieces[-1].append((node.ref, coord))
            for piece in pieces:
                if len(piece) < 2:
                    continue
                topology, coords = zip(*piece)
                road = Road(tags.get("name", "").strip(), kind, source, f"way/{way.id}", coords,
                            source=OSM_ROAD_SOURCE, eligible=osm_eligible(tags), topology=topology)
                for index in hits:
                    results[targets[index]["id"]].append(road)

    Handler().apply_file(str(path), locations=True, idx="flex_mem")
    print(f"Scanned {source} for {len(targets)} localities", flush=True)


def overture_eligible(segment):
    kind = segment["kind"]
    flags = {flag for row in segment["flags"] or () for flag in row["values"]}
    if flags & {"is_link", "is_under_construction", "is_part_of_parking_lot"}:
        return False
    surfaces = {rule["value"] for rule in segment["surface"] or ()}
    if surfaces & {"wood", "ice", "snow", "sand"}:
        return False
    permits = False
    for rule in segment["access"] or ():
        condition = {key: value for key, value in (rule["when"] or {}).items() if value}
        modes = condition.get("mode")
        if modes and not set(modes) & {"motor_vehicle", "motorcar", "vehicle", "car"}:
            continue
        if rule["access_type"] != "allowed" or condition.keys() & {"during", "using", "recognized"}:
            return False
        permits |= rule.get("between") is None and condition.keys() <= {"mode"}
    if re.search(r"\b(?:airport|airstrip|runway|winter trail|ice road|haul road)\b", segment["name"], re.I):
        return False
    if kind in PUBLIC_OSM_CLASSES:
        return True
    if kind == "service":
        return permits and segment["subclass"] not in {"driveway", "parking_aisle", "emergency_access"}
    return kind == "track" and permits and bool(surfaces) and surfaces <= {"paved", "gravel", "compacted"}


def read_osm_segments(path, groups, results, sources):
    archive = json.loads(path.read_text())
    release = archive["url"].split("/release/")[1].split("/")[0]
    shard = archive["url"].split("/")[-1]
    sources[shard] = digest(path)
    targets = [row for group in groups.values() for row in group]
    tree = STRtree([row["window"] for row in targets])
    for segment in archive["records"]:
        provenance = segment["sources"] or []
        if not provenance or any(item["dataset"] != "OpenStreetMap" or item["license"] != "ODbL-1.0"
                                 for item in provenance):
            continue
        osm_ways = [re.fullmatch(r"w(\d+)@\d+", item["record_id"] or "") for item in provenance]
        if not all(osm_ways):
            continue
        vertices = tuple(map(tuple, segment["vertices"]))
        if len(vertices) < 2:
            continue
        topology = [(segment["id"], i) for i in range(len(vertices))]
        for connector in segment["connectors"] or ():
            if connector["at"] in (0, 1):
                topology[0 if connector["at"] == 0 else -1] = connector["connector_id"]
        # A split segment can be derived from multiple OSM ways. Its published
        # Overture segment ID identifies the precise geometry in that case.
        feature = f"segment/{segment['id']}"
        if len(osm_ways) == 1:
            feature = f"w{osm_ways[0][1]}/{segment['id']}"
        road = Road(segment["name"], segment["kind"], f"overture-{release}-{shard.split('-')[1]}",
                    feature, vertices, OSM_ROAD_SOURCE, overture_eligible(segment), tuple(topology))
        for i in tree.query(LineString(vertices), predicate="intersects"):
            results[targets[i]["id"]].append(road)


def line_distance(anchor, road):
    return min(project(anchor, a, b)[0] for a, b in zip(road.vertices, road.vertices[1:]))


def class_evidence(roads, anchor):
    nearest = {}
    for road in roads:
        key = f"{road.source}|{road.code}|{'eligible' if road.eligible else 'excluded'}"
        metres = line_distance(anchor, road)
        if metres > SEARCH_M:
            continue
        if key not in nearest or metres < nearest[key]["distance_m"]:
            nearest[key] = {"distance_m": round(metres, 2), "file": road.archived_as,
                            "feature": road.feature, "name": road.name}
    return nearest


def baseline_explanation(roads, anchor, boundary):
    census = [road for road in roads if road.source == ROAD_SOURCE]
    standard = [road for road in census if road.code in ROAD_TYPES]
    eligible_vertices = {coord for road in standard for coord in road.vertices
                         if (distance(anchor, coord) <= NEAR_M
                             or boundary is not None and boundary.covers(Point(coord)))}
    if len(eligible_vertices) >= 2:
        return "Eligible source vertices exist. The nationwide gridding, nearest-candidate or spacing filters limited the baseline."
    if len(eligible_vertices) == 1:
        return "Only one distinct eligible Census vertex falls inside the original locality catchment."
    if any(line_distance(anchor, road) <= NEAR_M for road in standard):
        return "An eligible Census line enters the 2.2 km catchment, but its published vertices are outside it."
    if any(line_distance(anchor, road) <= NEAR_M for road in census):
        return "Census geometry inside 2.2 km is present only in classes omitted from the nationwide import."
    return "No Census road line was present within the nationwide 2.2 km nearby radius."


def documented_approach(city, roads, review, counties):
    """Use only original vertices along the authority's designated public approach."""
    area = box(*review["bounds"])
    verified = []
    for road in roads:
        if road.source != OSM_ROAD_SOURCE or not road.eligible or not road.feature.startswith(review["osm_way"]):
            continue
        # The surveyed approach ends at its parking access. Discard geometry
        # beyond that section rather than exposing service roads farther inside.
        nodes = zip(road.topology or road.vertices, road.vertices, strict=True)
        for inside, run in groupby(nodes, key=lambda node: area.covers(Point(node[1]))):
            part = list(run)
            if inside and len(part) >= 2:
                topology, vertices = zip(*part)
                verified.append(replace(road, name=review["name"], topology=topology, vertices=vertices))
    lon, lat = review["anchor"]
    return choose(dict(city, latitude=lat, longitude=lon), verified, None, counties)


def connected_candidates(roads, anchor, boundary, name):
    """Group exact source vertices on road components with an actual local anchor."""
    parents = {}
    vertices = {}
    anchored = set()
    named_anchors = set()

    def root(vertex):
        while parents[vertex] != vertex:
            parents[vertex] = parents[parents[vertex]]
            vertex = parents[vertex]
        return vertex

    for road in roads:
        if not road.eligible:
            continue
        nodes = zip(road.topology or road.vertices, road.vertices, strict=True)
        named = matching_name(name, road.name)
        anchor_limit = NAMED_ANCHOR_M if named else ANCHOR_M
        previous = None
        for vertex, coord in nodes:
            metres = distance(anchor, coord)
            inside = metres <= MAX_WITHIN_BOUNDARY_M and boundary is not None and boundary.covers(Point(coord))
            if metres > MAX_NEARBY_M and not inside:
                previous = None
                continue
            parents.setdefault(vertex, vertex)
            if previous is not None:
                prior_vertex, prior_coord = previous
                parents[root(vertex)] = root(prior_vertex)
                if project(anchor, prior_coord, coord)[0] <= anchor_limit:
                    anchored.update((prior_vertex, vertex))
                    if named:
                        named_anchors.update((prior_vertex, vertex))
            if inside or metres <= anchor_limit:
                anchored.add(vertex)
            if named and metres <= anchor_limit:
                named_anchors.add(vertex)
            old = vertices.get(vertex)
            if old is None or (not old[1].name and road.name):
                vertices[vertex] = (coord, road, metres, inside)
            previous = vertex, coord

    local = {root(coord) for coord in anchored}
    named_components = {root(coord) for coord in named_anchors}
    components = defaultdict(list)
    for vertex, (coord, road, metres, inside) in vertices.items():
        component = root(vertex)
        if component not in local:
            continue
        if metres > NEAR_M and not inside and component not in named_components:
            continue
        components[component].append((coord, road, metres, inside))
    return components.values()


def choose(city, roads, boundary, counties=None):
    anchor = city["longitude"], city["latitude"]
    # Census and OSM may trace the same road with different vertices. Connectivity
    # is derived separately so near-parallel lines never become false junctions.
    selections = []
    for source in (ROAD_SOURCE, OSM_ROAD_SOURCE):
        candidates = connected_candidates((r for r in roads if r.source == source), anchor, boundary, city["name"])
        for component in candidates:
            chosen = []
            for coord, road, metres, inside in sorted(component, key=lambda r: (not r[3], r[2], not r[1].name, r[0])):
                if source == OSM_ROAD_SOURCE and counties is not None and not any(
                        county.covers(Point(coord)) for county in counties):
                    continue
                if any(distance(coord, other["coordinate"]) < MIN_SEPARATION_M for other in chosen):
                    continue
                chosen.append({"coordinate": coord, "name": road.name, "source": source,
                               "file": road.archived_as, "feature": road.feature, "road_class": road.code,
                               "distance_m": round(metres, 2), "nearby": not inside})
                if road.corroborated_by:
                    chosen[-1]["corroborated_by"] = road.corroborated_by
                if len(chosen) == MAX_NEW_CHOICES:
                    break
            if len(chosen) >= 2:
                selections.append(chosen)
    if not selections:
        return []
    return min(selections, key=lambda r: (r[0]["nearby"], r[0]["distance_m"] > ANCHOR_M,
                                          -len(r), r[0]["source"] != OSM_ROAD_SOURCE, r[0]["distance_m"]))


def corroborate(roads):
    """Allow additional TIGER classes only on coincident OSM roads open to cars."""
    osm = [road for road in roads if road.eligible and road.source == OSM_ROAD_SOURCE]
    if not osm:
        return roads
    tree = STRtree([LineString(road.vertices) for road in osm])
    updated = []
    for road in roads:
        classes = OSM_CENSUS_CONFIRMATION.get(road.code)
        if road.source == ROAD_SOURCE and classes and road.name:
            line = LineString(road.vertices)
            for i in tree.query(line.buffer(.00015)):
                match = osm[i]
                if match.code not in classes or not match.name or place_key(road.name) != place_key(match.name):
                    continue
                if all(line_distance(coord, match) <= 8 for coord in road.vertices):
                    road = replace(road, eligible=True, corroborated_by=f"{match.archived_as}:{match.feature}")
                    break
        updated.append(road)
    return updated


def disposition(evidence, selected):
    eligible = [entry["distance_m"] for key, entry in evidence.items() if key.endswith("|eligible")]
    census = [entry["distance_m"] for key, entry in evidence.items()
              if key.startswith(ROAD_SOURCE) and key.endswith("|eligible")]
    if selected:
        if selected[0]["source"] == OSM_ROAD_SOURCE:
            return "OSM public-road component added"
        if not census or min(census) > NEAR_M or any(p["distance_m"] > NEAR_M for p in selected):
            return "Census road vertices recovered using verified boundary or named-road reach"
        return "Census road vertices recovered without national gridding or spacing limits"
    if not evidence:
        return "No road or path geometry intersected the inspected source window"
    if not eligible:
        return "Only excluded or restricted road/path classes found"
    if min(eligible) > ANCHOR_M:
        return "Mapped roads found without a sufficiently close or otherwise supported locality connection"
    return "Nearby mapped road geometry had fewer than two sufficiently separated, connected source vertices"


def scan(args):
    rows = json.loads(args.before.read_text())
    groups = state_groups(rows)
    access_reviews = json.loads(args.access_evidence.read_text()) if args.access_evidence else {}
    for group in groups.values():
        for row in group:
            row["window"] = window(row["longitude"], row["latitude"])
            review = access_reviews.get(row["id"], {})
            if municipal := review.get("municipal_anchor"):
                row["window"] = row["window"].union(window(municipal["longitude"], municipal["latitude"]))
    results = defaultdict(list)
    sources = {}
    boundaries = catalogue_boundaries(args.directory)
    for kind in ("place", "cousub"):
        path = args.directory / "boundaries" / f"cb_2025_us_{kind}_500k.zip"
        sources[path.name] = digest(path)
    locality_counties = read_census(args.directory, groups, results, sources)
    for state, path, snapshot in args.osm:
        read_osm(Path(path), groups[state], results, sources, snapshot)
    for path in args.osm_segments:
        read_osm_segments(path, groups, results, sources)
    decisions = []
    for row in rows:
        row.pop("window", None)
        roads = corroborate(results[row["id"]])
        if row["latitude"] is None:
            decisions.append(dict(row, selected=[], reason="No locality source coordinate", road_evidence={}))
            continue
        boundary = boundaries[row["state"]].get(row["id"])
        evidence = class_evidence(roads, (row["longitude"], row["latitude"]))
        row["baseline_limit"] = baseline_explanation(roads, (row["longitude"], row["latitude"]), boundary)
        review = access_reviews.get(row["id"])
        if review and "eligible_names" in review:
            names = set(map(place_key, review["eligible_names"]))
            roads = [replace(road, eligible=road.eligible and place_key(road.name) in names) for road in roads]
        if review and (approach := review.get("documented_approach")):
            selected = documented_approach(row, roads, approach, locality_counties[row["id"]])
        elif review and (municipal := review.get("municipal_anchor")):
            if boundary is None or not boundary.covers(Point(municipal["longitude"], municipal["latitude"])):
                raise ValueError(f"Municipal anchor lies outside the locality boundary for {row['id']}")
            selected = choose(dict(row, latitude=municipal["latitude"], longitude=municipal["longitude"]),
                              [road for road in roads if road.source == ROAD_SOURCE], boundary)
            selected = [point for point in selected if not point["nearby"]]
            if len(selected) < 2:
                selected = []
        elif not review or "eligible_names" in review:
            selected = choose(row, roads, boundary, locality_counties[row["id"]])
        else:
            selected = []
        if review:
            decisions.append(dict(row, selected=selected, reason=review["finding"], road_evidence=evidence,
                                  access_review=review))
        else:
            decisions.append(dict(row, selected=selected, reason=disposition(evidence, selected),
                                  road_evidence=evidence))
    result = {"sources_sha256": sources, "localities": decisions}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"{sum(bool(row['selected']) for row in decisions)} of {len(decisions)} gaps have a connected road pair")


def publish(args):
    manifest = json.loads(args.manifest.read_text())
    root = replace(local_settings(), username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    schemas = {"public": (root.database,), "demo": (DEMO_DB,), "both": (root.database, DEMO_DB)}
    targets = schemas[args.profile]
    for schema in targets:
        migrate(replace(root, database=schema))
    with transaction(root) as db:
        db.execute("SELECT GET_LOCK(%s,15) AS acquired", (f"{root.database}:citizen-roads",))
        if db.fetchone()["acquired"] != 1:
            raise RuntimeError("Could not lock the Citizen road catalogue")
        for schema in targets:
            for row in manifest["localities"]:
                if row["selected"]:
                    add_choices(db, schema, row)
    print(f"Applied the targeted road supplement to {', '.join(targets)}")


def add_choices(db, schema, locality):
    identifier = locality["id"]
    db.execute(f"""SELECT state_code,latitude,longitude FROM {schema}.citizen_geographies
                   WHERE id=%s""", (identifier,))
    registered = db.fetchone()
    if not registered or (registered["state_code"], registered["latitude"], registered["longitude"]) != (
            locality["state"], locality["latitude"], locality["longitude"]):
        raise ValueError(f"Missing or mismatched baseline geography {identifier}")
    db.execute(f"""SELECT c.position,p.id FROM {schema}.citizen_road_choices c
                   JOIN {schema}.citizen_road_points p ON p.id=c.point_id WHERE c.geography_id=%s""", (identifier,))
    assigned = {row["id"]: row["position"] for row in db.fetchall()}
    position = max(assigned.values(), default=0)
    for item in locality["selected"]:
        lon, lat = map(float, item["coordinate"])
        state = registered["state_code"]
        point_id = sha256(f"{state}:{lat.hex()}:{lon.hex()}".encode()).digest()[:16]
        if point_id in assigned:
            continue
        position += 1
        if position > MAX_CHOICES:
            raise ValueError(f"Supplement would exceed the public road choice limit for {identifier}")
        db.execute(f"""INSERT INTO {schema}.citizen_road_points
                       (id,state_code,latitude,longitude,road_name,source_file,source_feature,source_name)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE id=id""",
                   (point_id, state, lat, lon, item["name"], item["file"], item["feature"], item["source"]))
        db.execute(f"""INSERT INTO {schema}.citizen_road_choices (geography_id,position,point_id,nearby)
                       VALUES(%s,%s,%s,%s)""", (identifier, position, point_id, item["nearby"]))


def main():
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    inspection = modes.add_parser("scan")
    inspection.add_argument("--before", type=Path, required=True)
    inspection.add_argument("--directory", type=Path, default=ROOT / "data/us-road-points")
    inspection.add_argument("--osm", nargs=3, action="append", default=[], metavar=("STATE", "PBF", "SNAPSHOT"))
    inspection.add_argument("--osm-segments", type=Path, action="append", default=[])
    inspection.add_argument("--access-evidence", type=Path)
    inspection.add_argument("--output", type=Path, required=True)
    apply = modes.add_parser("apply")
    apply.add_argument("manifest", type=Path)
    apply.add_argument("--profile", choices=("public", "demo", "both"), default="both")
    args = parser.parse_args()
    (scan if args.mode == "scan" else publish)(args)


if __name__ == "__main__":
    main()
