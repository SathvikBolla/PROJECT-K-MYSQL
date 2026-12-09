"""Paginated public projections and serialized atomic dataset mutations."""
from hashlib import sha256
import json
from uuid import uuid4

from fastapi import HTTPException

from backend.database.connection import read_snapshot, transaction, writer_settings
from backend.government.analytics import validate_geography, where
from backend.routing.evidence import current_revision
from backend.services.revisions import add_audit, add_revision

ACCIDENT_SQL = """SELECT a.id, a.state_code AS state, a.city_id, c.name AS city, a.latitude, a.longitude,
    a.severity_code AS severity, a.original_severity, a.description, a.occurred_at, a.source_timezone, a.street,
    a.county, a.weather_condition, a.origin, a.source_name, a.source_id, a.source_reference, a.version,
    a.created_at, a.updated_at, a.deleted_at, a.revision_id, a.change_actor
    FROM accidents a LEFT JOIN cities c ON c.id=a.city_id"""
LOCATION_SQL = """SELECT l.id, c.state_code AS state, l.city_id, c.name AS city, l.name,
    l.latitude, l.longitude, l.active, l.source_id, l.source_name, l.version, l.change_actor,
    l.created_at, l.updated_at, l.deactivated_at, l.revision_id, l.road_node, l.extract_id, l.snap_distance_m,
    v.anchor_location_id, n.latitude AS road_latitude, n.longitude AS road_longitude,
    CASE WHEN NOT l.active THEN 'deactivated'
         WHEN v.location_id IS NOT NULL AND l.road_node IS NOT NULL AND l.snap_distance_m<=100
          AND x.source_sha256=v.graph_sha256 THEN 'validated'
         WHEN x.id IS NULL THEN 'unsupported'
         ELSE 'pending' END AS routing
    FROM locations l JOIN cities c ON c.id=l.city_id
    LEFT JOIN road_extracts x ON x.city_id=l.city_id
    LEFT JOIN road_nodes n ON n.extract_id=l.extract_id AND n.osm_node_id=l.road_node
    LEFT JOIN routing_location_checks v ON v.location_id=l.id"""
ACCIDENT_FIELDS = {"state": "state_code", "city_id": "city_id", "latitude": "latitude",
                   "longitude": "longitude", "severity": "severity_code", "description": "description",
                   "occurred_at": "occurred_at", "street": "street"}


def data_page(settings, *, entity, filters, text, order, limit, offset):
    accidents = entity == "accidents"
    if accidents:
        clauses, params = where(filters)
        statement = ACCIDENT_SQL
        sort = {"newest": "a.id DESC", "oldest": "a.id ASC", "date": "a.occurred_at DESC,a.id DESC"}[order]
        fields = ("a.source_id", "a.description", "a.street", "c.name", "CAST(a.id AS CHAR)")
    else:
        statement = LOCATION_SQL
        clauses, params = ["l.active=1"], []
        if filters.state:
            clauses.append("c.state_code=%s")
            params.append(filters.state)
        if filters.city_id:
            clauses.append("l.city_id=%s")
            params.append(filters.city_id)
        sort = {"newest": "l.id DESC", "oldest": "l.id ASC", "date": "l.updated_at DESC,l.id DESC"}[order]
        fields = ("l.name", "l.source_id", "c.name", "CAST(l.id AS CHAR)")
    if text:
        clauses.append("(" + " OR ".join(f"LOCATE(LOWER(%s), LOWER({column}))>0" for column in fields) + ")")
        params.extend([text.strip()] * len(fields))
    with transaction(settings) as db:
        read_snapshot(db)
        revision = current_revision(db)
        validate_geography(db, filters.state, filters.city_id)
        db.execute(f"{statement} WHERE {' AND '.join(clauses)} ORDER BY {sort} LIMIT %s OFFSET %s",
                   (*params, limit + 1, offset))
        rows = db.fetchall()
    return {"revision": revision, "items": rows[:limit],
            "next_offset": offset + limit if len(rows) > limit and offset + limit <= 200000 else None}


def record(db, entity, key, *, include_inactive=False):
    if entity == "accidents":
        sql, prefix, condition = ACCIDENT_SQL, "a", "a.deleted_at IS NULL"
    else:
        sql, prefix, condition = LOCATION_SQL, "l", "l.active=1"
    db.execute(f"{sql} WHERE {prefix}.id=%s" + ("" if include_inactive else f" AND {condition}"), (key,))
    return db.fetchone()


def required_record(db, entity, key):
    row = record(db, entity, key)
    if not row:
        raise HTTPException(404, "The record is unavailable.")
    return row


def check_version(row, version):
    if row["version"] != version:
        raise HTTPException(409, "This record changed. Reload it before submitting another edit.")


def lock_dataset(db):
    db.execute("SELECT id FROM dataset_write_lock WHERE id=1 FOR UPDATE")
    if not db.fetchone():
        raise RuntimeError("Missing dataset revision lock")


def create_key(db, entity, data):
    key = str(data.pop("request_key"))
    digest = sha256(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()
    db.execute(f"SELECT id, request_sha256 FROM {entity} WHERE request_key=%s", (key,))
    previous = db.fetchone()
    if previous and previous["request_sha256"] != digest:
        raise HTTPException(409, "This submission key was already used for different data.")
    return key, digest, previous


def changes(model, entity):
    patch = model.model_dump(exclude_unset=True, exclude={"expected_version"})
    nullable = {"street", "occurred_at"} if entity == "accidents" else set()
    if not patch or any(value is None and key not in nullable for key, value in patch.items()):
        raise HTTPException(422, "Submit at least one valid editable field.")
    return patch


def append_change(db, action, entity, key, actor, rev, before):
    after = record(db, entity, key, include_inactive=True)
    details = json.loads(json.dumps({"previous": before, "updated": after}, default=str))
    add_audit(db, action, entity.removesuffix("s"), actor=actor, entity_id=str(key),
              revision_id=rev, details=details)
    return {"revision": rev, "item": after}


def mutate_accident(settings, actor, action, model, key=None):
    with transaction(writer_settings(settings)) as db:
        lock_dataset(db)
        if action == "create":
            data = model.model_dump()
            token, digest, prior = create_key(db, "accidents", data)
            if prior:
                return {"revision": current_revision(db), "item": required_record(db, "accidents", prior["id"]),
                        "replayed": True}
            validate_geography(db, data["state"], data["city_id"], required=True)
            rev = add_revision(db, "accident_create")
            db.execute("""INSERT INTO accidents
                (state_code,city_id,latitude,longitude,severity_code,description,occurred_at,street,
                 origin,source_name,source_id,source_reference,change_actor,revision_id,request_key,request_sha256)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'government','Government entry',%s,%s,%s,%s,%s,%s)""",
                       (*(data[k] for k in ACCIDENT_FIELDS), str(uuid4()), data["source_reference"],
                        actor.value, rev, token, digest))
            return append_change(db, action, "accidents", db.lastrowid, actor, rev, None)
        before = required_record(db, "accidents", key)
        check_version(before, model.expected_version)
        rev = add_revision(db, f"accident_{action}")
        if action == "delete":
            db.execute("""UPDATE accidents SET deleted_at=UTC_TIMESTAMP(6), version=version+1,
                          change_actor=%s, revision_id=%s WHERE id=%s AND version=%s""",
                       (actor.value, rev, key, model.expected_version))
        else:
            edited = changes(model, "accidents")
            validate_geography(db, edited.get("state", before["state"]), edited.get("city_id", before["city_id"]))
            clauses = ", ".join(ACCIDENT_FIELDS[field] + "=%s" for field in edited)
            db.execute(f"""UPDATE accidents SET {clauses}, version=version+1, change_actor=%s,revision_id=%s
                           WHERE id=%s AND version=%s""",
                       (*edited.values(), actor.value, rev, key, model.expected_version))
        return append_change(db, action, "accidents", key, actor, rev, before)
