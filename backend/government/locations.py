"""Validate a managed location against the installed pilot graph before publishing."""
from datetime import datetime, timezone
from time import monotonic
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from backend.database.connection import transaction, writer_settings
from backend.government.analytics import validate_geography
from backend.government.management import append_change, changes, check_version, create_key, lock_dataset, required_record
from backend.routing.catalogue import coverage, eligible, pilot_city, signature
from backend.routing.engine import RoutingLimit, Trip, shortest
from backend.routing.evidence import current_revision
from backend.routing.geo import distance
from backend.routing.store import PILOTS
from backend.services.revisions import add_revision

DRIVEABLE_NEIGHBOURHOOD = {"residential", "living_street", "tertiary", "unclassified", "secondary", "primary"}


def snap_and_prove(settings, store, state, city_id, longitude, latitude):
    with transaction(settings) as db:
        validate_geography(db, state, city_id, required=True)
        city = pilot_city(db, city_id)
        if coverage(city) != "partial":
            return None
        anchors = eligible(db, city)
    envelope, zone = PILOTS[state, city["name"]]
    south, west, north, east = envelope
    if not (south <= latitude <= north and west <= longitude <= east):
        return None
    try:
        graph = store.get(city["extract_id"], city["source_sha256"], envelope)
    except ValueError:
        return None
    depart = datetime.now(ZoneInfo(zone))
    trip = Trip(graph, depart)
    point = longitude, latitude
    candidates = []
    for node, road_point in graph.nodes.items():
        if abs(road_point[0] - longitude) > .002 or abs(road_point[1] - latitude) > .001:
            continue
        metres = distance(point, road_point)
        street_edges = [i for i in graph.out[node] if trip.seconds[i] and
                        graph.tags[graph.edges[i].way].get("highway") in DRIVEABLE_NEIGHBOURHOOD]
        if metres <= 100 and street_edges:
            candidates.append((metres, node, street_edges[0]))
    deadline = monotonic() + 1.4
    anchors.sort(key=lambda entry: distance(point, (entry["longitude"], entry["latitude"])))
    for metres, node, street in sorted(candidates)[:4]:
        try:
            for anchor in anchors[:8]:
                end = anchor["road_node"]
                if end == node or end not in graph.nodes:
                    continue
                if shortest(trip, node, end, deadline, maximum=35000) and shortest(trip, end, node, deadline, maximum=35000):
                    return {"extract_id": city["extract_id"], "road_node": node, "snap_distance_m": metres,
                            "graph_sha256": city["source_sha256"], "anchor_id": anchor["id"],
                            "road_context": graph.edges[street].name,
                            "checked": depart.astimezone(timezone.utc).replace(tzinfo=None)}
        except RoutingLimit:
            break
    return None


def mutate_location(settings, store, actor, action, model, key=None):
    payload = model.model_dump(exclude_unset=True, exclude={"expected_version"})
    if action == "update":
        payload = changes(model, "locations")
    edited = None
    proof = None
    preserve_snap = False
    if action != "deactivate":
        with transaction(settings) as reader:
            old = required_record(reader, "locations", key) if key else None
        if old:
            check_version(old, model.expected_version)
        edited = dict(old or {}, **payload)
        preserve_snap = bool(old and old["routing"] == "validated" and
                             all(old[k] == edited[k] for k in ("city_id", "latitude", "longitude")))
        if not preserve_snap:
            proof = snap_and_prove(settings, store, *(edited[k] for k in ("state", "city_id", "longitude", "latitude")))
    with transaction(writer_settings(settings)) as db:
        lock_dataset(db)
        before = required_record(db, "locations", key) if key else None
        if before:
            check_version(before, model.expected_version)
        if action == "create":
            token, digest, prior = create_key(db, "locations", payload)
            if prior:
                return {"revision": current_revision(db), "item": required_record(db, "locations", prior["id"]),
                        "replayed": True}
        if edited:
            validate_geography(db, edited["state"], edited["city_id"], required=True)
        if proof:
            # The route proof was computed outside the write lock. Verify its anchor still qualifies.
            live_city = pilot_city(db, edited["city_id"])
            if not any(item["id"] == proof["anchor_id"] for item in eligible(db, live_city)):
                proof = None
        rev = add_revision(db, f"location_{action}")
        snap = tuple(proof[k] for k in ("extract_id", "road_node", "snap_distance_m")) if proof else (None, None, None)
        if action == "create":
            from uuid import uuid4
            db.execute("""INSERT INTO locations (city_id,name,latitude,longitude,source_name,source_id,
                          extract_id,road_node,snap_distance_m,revision_id,change_actor,request_key,request_sha256)
                          VALUES (%s,%s,%s,%s,'Government entry',%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (*(edited[k] for k in ("city_id", "name", "latitude", "longitude")), str(uuid4()),
                        *snap, rev, actor.value, token, digest))
            key = db.lastrowid
        elif action == "deactivate":
            db.execute("""UPDATE locations SET active=0,deactivated_at=UTC_TIMESTAMP(6),version=version+1,
                          revision_id=%s,change_actor=%s WHERE id=%s AND version=%s""",
                       (rev, actor.value, key, model.expected_version))
        else:
            if preserve_snap:
                snap = tuple(before[k] for k in ("extract_id", "road_node", "snap_distance_m"))
            db.execute("""UPDATE locations SET city_id=%s,name=%s,latitude=%s,longitude=%s,
                          extract_id=%s,road_node=%s,snap_distance_m=%s,version=version+1,revision_id=%s,
                          change_actor=%s WHERE id=%s AND version=%s""",
                       (*(edited[k] for k in ("city_id", "name", "latitude", "longitude")),
                        *snap, rev, actor.value, key, model.expected_version))
        if proof:
            row = required_record(db, "locations", key)
            db.execute("""INSERT INTO routing_location_checks
                          (location_id,input_sha256,graph_sha256,anchor_location_id,road_context,checked_departure)
                          VALUES (%s,%s,%s,%s,%s,%s) AS incoming
                          ON DUPLICATE KEY UPDATE input_sha256=incoming.input_sha256,graph_sha256=incoming.graph_sha256,
                          anchor_location_id=incoming.anchor_location_id,road_context=incoming.road_context,
                          checked_departure=incoming.checked_departure""",
                       (key, signature(row), proof["graph_sha256"], proof["anchor_id"], proof["road_context"], proof["checked"]))
        return append_change(db, action, "locations", key, actor, rev, before)
