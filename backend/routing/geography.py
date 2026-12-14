"""Citizen geography and public pickup choices, independent of pilot graphs."""
from collections import Counter
from hashlib import sha256
from math import cos, radians
import re
import unicodedata

from fastapi import HTTPException

from backend.routing.geo import distance

GEOGRAPHY_TABLES = ("citizen_geography_states", "citizen_geographies", "citizen_geography_links",
                    "citizen_road_points", "citizen_road_choices", "citizen_road_imports")
GEOGRAPHY_PATTERN = r"^(?:(?:place|town|gnis|history):[0-9]{1,16}|osm:[a-f0-9]{32})$"
CENSUS_SOURCE = "US Census Bureau 2025 Gazetteer"
HISTORY_SOURCE = "Project K historical accident dataset"
US_STATES = frozenset("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())


def place_key(name):
    """Match administrative variants without changing their displayed spellings."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", name.casefold())
                    if not unicodedata.combining(char))
    parts = re.findall(r"[a-z0-9]+", plain)
    terms = {"st": "saint", "ft": "fort", "mt": "mount"}
    normalized = " ".join(terms.get(part, part) for part in parts)
    return {"nyc": "new york", "new york city": "new york",
            "washington dc": "washington", "district of columbia": "washington"}.get(normalized, normalized)


def states(db):
    db.execute("SELECT code, name FROM citizen_geography_states ORDER BY name")
    return db.fetchall()


def cities(db, state):
    db.execute("SELECT code FROM citizen_geography_states WHERE code=%s", (state,))
    if not db.fetchone():
        raise HTTPException(404, "State was not found.")
    db.execute("""SELECT id, name, context, latitude, longitude, source
                  FROM citizen_geographies WHERE state_code=%s
                  UNION ALL
                  SELECT CONCAT('history:', c.id),c.name,'',NULL,NULL,%s
                  FROM cities c LEFT JOIN citizen_geography_links l ON l.city_id=c.id
                  WHERE c.state_code=%s AND l.city_id IS NULL
                  ORDER BY name,id""", (state, HISTORY_SOURCE, state))
    rows = db.fetchall()
    db.execute("""SELECT l.geography_id,c.name FROM citizen_geography_links l
                  JOIN cities c ON c.id=l.city_id WHERE l.state_code=%s ORDER BY c.name""", (state,))
    aliases = {}
    for row in db.fetchall():
        aliases.setdefault(row["geography_id"], []).append(row["name"])
    duplicates = Counter(place_key(row["name"]) for row in rows)
    for row in rows:
        row["aliases"] = [alias for alias in aliases.get(row["id"], []) if alias != row["name"]]
        row["label"] = row["name"]
        if duplicates[place_key(row["name"])] > 1 and row["context"]:
            row["label"] += f' ({row["context"]})'
    labels = Counter(row["label"] for row in rows)
    for row in rows:
        if labels[row["label"]] > 1:
            if row["latitude"] is not None:
                row["label"] += f' · {row["latitude"]:.5f}, {row["longitude"]:.5f}'
            else:
                row["label"] += " (historical spelling)"
    return rows


def context(db, geography):
    if geography.startswith("history:"):
        key = int(geography.split(":")[1])
        db.execute("""SELECT c.id,c.name,c.state_code AS state,s.name AS state_name,
                      s.latitude AS state_latitude,s.longitude AS state_longitude
                      FROM cities c JOIN citizen_geography_states s ON s.code=c.state_code
                      LEFT JOIN citizen_geography_links l ON l.city_id=c.id
                      WHERE c.id=%s AND l.city_id IS NULL""", (key,))
        row = db.fetchone()
        if not row:
            raise HTTPException(404, "City was not found.")
        db.execute("""SELECT AVG(latitude) AS latitude,AVG(longitude) AS longitude FROM accidents
                      WHERE state_code=%s AND city_id=%s AND origin='historical'""", (row["state"], key))
        center = db.fetchone()
        return dict(row, id=geography, historical_ids=[key], aliases=[],
                    latitude=center["latitude"] if center["latitude"] is not None else row["state_latitude"],
                    longitude=center["longitude"] if center["longitude"] is not None else row["state_longitude"])
    db.execute("""SELECT g.id,g.name,g.official_name,g.latitude,g.longitude,g.state_code AS state,s.name AS state_name
                  FROM citizen_geographies g JOIN citizen_geography_states s ON s.code=g.state_code
                  WHERE g.id=%s""", (geography,))
    row = db.fetchone()
    if not row:
        raise HTTPException(404, "City was not found.")
    db.execute("""SELECT c.id,c.name FROM citizen_geography_links l JOIN cities c ON c.id=l.city_id
                  WHERE l.geography_id=%s ORDER BY c.id""", (geography,))
    linked = db.fetchall()
    row["historical_ids"] = [city["id"] for city in linked]
    row["aliases"] = [row["official_name"], *(city["name"] for city in linked)]
    db.execute("""SELECT EXISTS(SELECT 1 FROM citizen_geographies
                  WHERE state_code=%s AND name=%s AND id<>%s) AS ambiguous""",
               (row["state"], row["name"], row["id"]))
    row["ambiguous"] = bool(db.fetchone()["ambiguous"])
    return row


def source_choice(city, key, name, label, latitude, longitude, source, source_id):
    return {"id": key, "name": name, "label": label, "longitude": longitude, "latitude": latitude,
            "city": city["name"], "state": city["state"], "source_name": source, "source_id": source_id}


def saved_locations(db, city, location_id=None):
    if not city["historical_ids"]:
        return []
    restriction = " AND l.id=%s" if location_id is not None else ""
    args = (tuple(city["historical_ids"]),) + ((location_id,) if location_id is not None else ())
    db.execute("""SELECT l.id,l.name,l.city_id,l.latitude,l.longitude,l.source_name,l.source_id
                  FROM locations l WHERE l.city_id IN %s AND l.active""" + restriction +
               " ORDER BY l.name,l.id LIMIT 250", args)
    return [
        dict(source_choice(city, row["id"], row["name"], f'{row["name"]} · {row["latitude"]:.5f}, {row["longitude"]:.5f}',
                           row["latitude"], row["longitude"], row["source_name"], row["source_id"]),
             historical_city=row["city_id"])
        for row in db.fetchall()
    ]


def historical_points(db, city, choice_id=None):
    if not city["historical_ids"]:
        return []
    db.execute("""SELECT latitude,longitude,COUNT(*) AS frequency
                  FROM accidents WHERE state_code=%s AND city_id IN %s AND origin='historical' AND deleted_at IS NULL
                  AND latitude BETWEEN -85 AND 85 AND latitude<>0 AND longitude<>0
                  GROUP BY latitude,longitude ORDER BY frequency DESC,latitude,longitude LIMIT %s""",
               (city["state"], tuple(city["historical_ids"]), 200000 if choice_id else 50))
    result = []
    for row in db.fetchall():
        lat, lon = row["latitude"], row["longitude"]
        ref = sha256(repr((city["id"], lat, lon)).encode()).hexdigest()[:32]
        if choice_id is None or choice_id == "hist:" + ref:
            label = f"Historical reference point ({lat:.6f}, {lon:.6f})"
            result.append(source_choice(city, "hist:" + ref, label, label, lat, lon, HISTORY_SOURCE, ref))
            if choice_id:
                break
    return result


ROAD_SOURCE = "US Census Bureau 2025 TIGER/Line roads"
OSM_ROAD_SOURCE = "OpenStreetMap contributors (ODbL)"
ROAD_FIELDS = "LOWER(HEX(p.id)) AS id,p.road_name,p.latitude,p.longitude,p.source_file,p.source_feature,p.source_name"


def road_choices(db, city, choice_id=None):
    if city["id"].startswith("osm:"):
        rows = nearby_road_points(db, city)
    else:
        sql = f"""SELECT {ROAD_FIELDS}, c.nearby
                   FROM citizen_road_choices c JOIN citizen_road_points p ON p.id=c.point_id
                   WHERE c.geography_id=%s AND p.state_code=%s"""
        args = (city["id"], city["state"])
        if choice_id:
            sql += " AND p.id=UNHEX(%s)"
            args += (choice_id,)
        db.execute(sql + " ORDER BY c.position LIMIT 18", args)
        rows = db.fetchall()
    result = []
    for row in rows:
        if choice_id and row["id"] != choice_id:
            continue
        name = row["road_name"] or "Unnamed road"
        lat, lon = row["latitude"], row["longitude"]
        kind = "Nearby mapped road point" if row["nearby"] else "Mapped road point"
        label = f"{name} · {kind} ({lat:.6f}, {lon:.6f})"
        result.append(source_choice(city, "road:" + row["id"], name, label, lat, lon, row["source_name"],
                                    f'{row["source_file"]}:{row["source_feature"]}'))
    return result


def nearby_road_points(db, city):
    lat, lon = city["latitude"], city["longitude"]
    lon_span = .022 / max(.1, cos(radians(lat)))
    db.execute(f"""SELECT {ROAD_FIELDS},TRUE AS nearby FROM citizen_road_points p
                   WHERE p.state_code=%s AND p.latitude BETWEEN %s AND %s AND p.longitude BETWEEN %s AND %s
                   ORDER BY POW(p.latitude-%s,2)+POW((p.longitude-%s)*%s,2),p.id LIMIT 18""",
               (city["state"], lat-.022, lat+.022, lon-lon_span, lon+lon_span, lat, lon, cos(radians(lat))))
    return [row for row in db.fetchall() if distance((lon, lat), (row["longitude"], row["latitude"])) <= 2200]


def automatic_locations(db, city):
    unique = {}
    # First choice for each exact point retains the strongest identity.
    for group in (saved_locations(db, city), historical_points(db, city), road_choices(db, city)):
        for item in group:
            unique.setdefault((item["latitude"], item["longitude"]), item)
    items = list(unique.values())
    # Show mapped road options on the first page even in cities rich in accident history.
    priority = {"road:": 1, "hist:": 2}
    return sorted(items, key=lambda item: priority.get(str(item["id"])[:5], 0))
