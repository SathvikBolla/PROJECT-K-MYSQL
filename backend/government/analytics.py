"""Indexed historical summaries and bounded Web Mercator cell aggregation."""
from collections import OrderedDict
from math import asinh, atan, cos, degrees, floor, pi, radians, sinh, tan
from threading import Lock

from fastapi import HTTPException
from pymysql.cursors import SSDictCursor

from backend.database.connection import read_snapshot, transaction
from backend.routing.evidence import SEVERITIES, current_revision

MAX_MERCATOR_LAT = 85.05112878
CELL_CAP = 900


def where(filters, alias="a"):
    terms, params = [f"{alias}.deleted_at IS NULL"], []
    for field, value in (("state_code", filters.state), ("city_id", filters.city_id),
                         ("severity_code", filters.severity), ("origin", filters.origin)):
        if value is not None:
            terms.append(f"{alias}.{field}=%s")
            params.append(value)
    if filters.unassigned:
        terms.append(f"{alias}.city_id IS NULL")
    if filters.start:
        terms.append(f"{alias}.occurred_at >= %s")
        params.append(filters.start)
    if filters.end:
        terms.append(f"{alias}.occurred_at < DATE_ADD(%s, INTERVAL 1 DAY)")
        params.append(filters.end)
    return terms, params


def validate_geography(db, state, city_id, *, required=False):
    if city_id is None:
        if required:
            raise HTTPException(422, "Select a city assigned to the selected state.")
        if state:
            db.execute("SELECT code FROM states WHERE code=%s", (state,))
            if not db.fetchone():
                raise HTTPException(422, "State is outside the dataset catalogue.")
        return
    db.execute("SELECT state_code FROM cities WHERE id=%s", (city_id,))
    item = db.fetchone()
    if not item or item["state_code"] != state:
        raise HTTPException(422, "The selected city does not belong to the selected state.")


def check_revision(db, expected):
    revision = current_revision(db)
    if expected is not None and expected != revision:
        raise HTTPException(409, "The dataset changed. Refresh the selected Government view.")
    return revision


def percentages(counts):
    total = sum(counts.values())
    return {name: round(value * 100 / total, 2) if total else 0 for name, value in counts.items()}


def severity(settings, filters, expected):
    with transaction(settings) as db:
        read_snapshot(db)
        revision = check_revision(db, expected)
        validate_geography(db, filters.state, filters.city_id)
        clauses, params = where(filters)
        db.execute(f"""SELECT a.severity_code, COUNT(*) AS n, SUM(a.city_id IS NULL) AS unassigned,
                       MIN(a.latitude) AS south, MIN(a.longitude) AS west, MAX(a.latitude) AS north,
                       MAX(a.longitude) AS east FROM accidents a WHERE {' AND '.join(clauses)}
                       GROUP BY a.severity_code""", params)
        rows = db.fetchall()
    counts = dict.fromkeys(SEVERITIES, 0)
    counts.update({r["severity_code"]: r["n"] for r in rows})
    extent = ([min(r["south"] for r in rows), min(r["west"] for r in rows),
               max(r["north"] for r in rows), max(r["east"] for r in rows)] if rows else None)
    return {"revision": revision, "total": sum(counts.values()), "counts": counts,
            "percentages": percentages(counts), "unassigned": sum(int(r["unassigned"]) for r in rows),
            "bounds": extent, "status": "complete" if rows else "empty"}


def world(lon, lat):
    lat = max(-MAX_MERCATOR_LAT, min(MAX_MERCATOR_LAT, lat))
    return (lon + 180) / 360, (.5 - asinh(tan(radians(lat))) / (2 * pi))


def coordinates(x, y):
    return x * 360 - 180, degrees(atan(sinh(pi * (1 - 2 * y))))


def cell_level(view, zoom):
    south, west, north, east = view
    x0, y1 = world(west, south)
    x1, y0 = world(east, north)
    level = zoom + 4
    while (1 + (x1 - x0) * 2**level) * (1 + (y1 - y0) * 2**level) > 8000:
        level -= 1
    return level


def aggregate(rows, view, zoom):
    level = cell_level(view, zoom)
    scale = 2**level
    groups = {}
    total = 0
    for row in rows:
        x, y = world(row["longitude"], row["latitude"])
        key = min(scale-1, floor(x * scale)), min(scale-1, max(0, floor(y * scale)))
        if key not in groups:
            groups[key] = dict.fromkeys(SEVERITIES, 0)
        groups[key][row["severity_code"]] += 1
        total += 1
    selected = sorted(groups.items(), key=lambda entry: (-sum(entry[1].values()), entry[0]))[:CELL_CAP]
    cells = []
    for (x, y), counts in selected:
        lon, lat = coordinates((x + .5) / scale, (y + .5) / scale)
        metres = 40_075_016.7 * cos(radians(lat)) / scale
        size_km2 = max(1e-10, (metres / 1000) ** 2)
        count = sum(counts.values())
        cells.append({"id": f"{level}/{x}/{y}", "longitude": lon, "latitude": lat,
                      "counts": counts, "total": count, "density_per_km2": count / size_km2,
                      "width_m": round(metres, 1)})
    return {"cells": cells, "visible_total": total, "represented_total": sum(cell["total"] for cell in cells),
            "grid_level": level, "status": "partial" if len(groups) > CELL_CAP else "complete" if total else "empty"}


class SpatialCache:
    def __init__(self):
        self.lock = Lock()
        self.entries = OrderedDict()

    def load(self, settings, filters, expected, view, zoom):
        with transaction(settings) as db:
            read_snapshot(db)
            revision = check_revision(db, expected)
            validate_geography(db, filters.state, filters.city_id)
            key = revision, filters.model_dump_json(), view, zoom
            with self.lock:
                cached = self.entries.get(key)
                if cached is not None:
                    self.entries.move_to_end(key)
                    return cached
            south, west, north, east = view
            terms, params = where(filters)
            terms.extend(("a.latitude BETWEEN %s AND %s", "a.longitude BETWEEN %s AND %s"))
            params.extend((south, north, west, east))
            index = "ix_accidents_scope" if filters.state else "ix_accidents_geo"
            with db.connection.cursor(SSDictCursor) as rows:
                rows.execute(f"""SELECT /*+ MAX_EXECUTION_TIME(3500) */ a.latitude, a.longitude, a.severity_code
                    FROM accidents a FORCE INDEX ({index}) WHERE {' AND '.join(terms)}""", params)
                result = dict(aggregate(rows, view, zoom), revision=revision)
            with self.lock:
                self.entries[key] = result
                self.entries.move_to_end(key)
                if len(self.entries) > 32:
                    self.entries.popitem(last=False)
            return result
