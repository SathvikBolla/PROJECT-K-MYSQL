"""Import the US Census Gazetteer and USGS populated places into Project K MySQL."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from dataclasses import replace
import hashlib
from io import TextIOWrapper
from math import isfinite, pi, sqrt
import os
from pathlib import Path
import re
import zipfile

import httpx

from backend.config import ROOT
from backend.database.connection import connect, transaction
from backend.routing.geo import distance
from backend.routing.geography import CENSUS_SOURCE, GEOGRAPHY_TABLES, US_STATES, place_key
from scripts.bootstrap_database import local_settings
from scripts.migrate import migrate
from scripts.setup_government_demo import DEMO_DB, DEMO_READER

CENSUS = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/"
GNIS_SOURCE = "USGS GNIS Populated Places"
ARCHIVES = {
    "state": (CENSUS + "2025_Gaz_state_national.zip", "5c0bb56f4824af366538d73bffd229e790d301356624302eeca24d09cf27ba30"),
    "place": (CENSUS + "2025_Gaz_place_national.zip", "49644173a453469d9bd77fb7a493b027f87567e209edaf2078aac7543ac2ee29"),
    "town": (CENSUS + "2025_Gaz_cousubs_national.zip", "5e498edbf27e2426ec6661415851ea42c6a635f3cc3a2b79eccc2c3c19b2892e"),
    "gnis": ("https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/Topical/PopulatedPlaces_National_Text.zip", "31c835c0512e4f1079f5ae6218aefa948743c61832dc5a21c656c9d2b71e9599"),
}
DESIGNATIONS = re.compile(
    r" (city and borough|metropolitan government \(balance\)|unified government \(balance\)|"
    r"metro government \(balance\)|consolidated government \(balance\)|municipality|"
    r"borough|township|village|comunidad|zona urbana|corporation|city|town|CDP)$", re.IGNORECASE,
)


def archive(directory, key):
    url, expected = ARCHIVES[key]
    path = directory / (key + ".zip")
    if not path.is_file():
        temporary = path.with_suffix(".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=90) as response, temporary.open("wb") as out:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                out.write(chunk)
                if out.tell() > 25_000_000:
                    raise ValueError(f"{key} archive exceeded 25 MB")
        if expected and hashlib.sha256(temporary.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{key} source archive does not match the recorded SHA-256")
        temporary.replace(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected and digest != expected:
        raise ValueError(f"{path} does not match the recorded SHA-256")
    print(f"{key} SHA-256 {digest}", flush=True)
    return path


def records(path):
    with zipfile.ZipFile(path) as zipped:
        table, = [item for item in zipped.infolist() if item.filename.lower().endswith(".txt")]
        with zipped.open(table) as raw, TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="|")
            reader.fieldnames = [name.strip() for name in reader.fieldnames]
            yield from reader


def census_coords(row):
    return float(row["INTPTLAT"]), float(row["INTPTLONG"])


def census_name(official):
    suffix = DESIGNATIONS.search(official)
    return ((official[:suffix.start()], suffix.group(1)) if suffix else (official, "Census place"))


def candidates_by_name(places):
    result = defaultdict(list)
    for row in places:
        result[row[1], place_key(row[2])].append(row)
    return result


def nearby(row, candidates, radius):
    return any(distance((row[6], row[5]), (other[6], other[5])) <= radius for other in candidates)


def sources(directory):
    directory.mkdir(parents=True, exist_ok=True)
    state_rows = [row for row in records(archive(directory, "state")) if row["USPS"] in US_STATES]
    state_codes = {row["GEOID"]: row["USPS"] for row in state_rows}
    states = [(row["USPS"], row["NAME"], *census_coords(row)) for row in state_rows]
    if {row[0] for row in states} != US_STATES or len(states) != 51:
        raise ValueError("Census file must contain 50 states and DC")

    places = []
    census_radii = {}
    for row in records(archive(directory, "place")):
        if row["USPS"] not in US_STATES:
            continue
        name, kind = census_name(row["NAME"])
        places.append(("place:" + row["GEOID"], row["USPS"], name, row["NAME"], kind,
                       *census_coords(row), CENSUS_SOURCE))
        area = int(row["ALAND"]) + int(row["AWATER"])
        census_radii[places[-1][0]] = max(12_000, min(85_000, 4.5 * sqrt(area / pi)))
    by_name = candidates_by_name(places)
    for row in records(archive(directory, "town")):
        if row["USPS"] not in US_STATES or row["FUNCSTAT"] != "A":
            continue
        name, kind = census_name(row["NAME"])
        if kind not in {"town", "township", "village", "borough", "city"}:
            continue
        place = ("town:" + row["GEOID"], row["USPS"], name, row["NAME"], kind,
                 *census_coords(row), CENSUS_SOURCE)
        if not nearby(place, by_name[place[1], place_key(name)], 16_000):
            places.append(place)
    by_name = candidates_by_name(places)
    gnis = []
    features = defaultdict(list)
    for row in records(archive(directory, "gnis")):
        name, state = row["feature_name"], state_codes.get(row["state_numeric"])
        if (state not in US_STATES or row["feature_class"] != "Populated Place" or row["bgn_type"] == "Vacated"
                or name.casefold().endswith(" (historical)") or not row["prim_lat_dec"] or not row["prim_long_dec"]):
            continue
        place = ("gnis:" + row["feature_id"], state, name, name, row["county_name"] + " · USGS",
                 float(row["prim_lat_dec"]), float(row["prim_long_dec"]), GNIS_SOURCE)
        key = state, place_key(name), row["county_numeric"]
        if not nearby(place, features[key], 120):
            features[key].append(place)
            gnis.append(place)
    gnis_by_name = candidates_by_name(gnis)
    centers = {}
    for place in gnis:
        key = place[1], place_key(place[2])
        candidates = by_name[key]
        if len(candidates) == len(gnis_by_name[key]) == 1:
            census = candidates[0]
            if nearby(place, candidates, census_radii.get(census[0], 12000)):
                centers[census[0]] = place
                continue
        if not nearby(place, candidates, 12000):
            places.append(place)
    places = [
        (*place[:5], centers[place[0]][5], centers[place[0]][6],
         f"{CENSUS_SOURCE}; USGS GNIS {centers[place[0]][0].split(':')[1]}")
        if place[0] in centers else place for place in places
    ]
    if len(places) != len({row[0] for row in places}) or any(
            not isfinite(lat) or not isfinite(lon) or not (-85 <= lat <= 85 and -180 <= lon <= 180)
            for _, _, _, _, _, lat, lon, _ in places):
        raise ValueError("The source catalogue contains duplicate IDs or invalid coordinates")
    return states, places


def aliases(db, places):
    by_name = candidates_by_name(places)
    db.execute("""SELECT c.id,c.state_code,c.name,AVG(a.latitude) AS lat,AVG(a.longitude) AS lon
                  FROM cities c LEFT JOIN accidents a ON a.city_id=c.id AND a.state_code=c.state_code
                  AND a.origin='historical'
                  GROUP BY c.id,c.state_code,c.name""")
    result = []
    for row in db.fetchall():
        candidates = by_name[row["state_code"], place_key(row["name"])]
        if not candidates or row["lat"] is None:
            continue
        distances = sorted((distance((row["lon"], row["lat"]), (other[6], other[5])), other[0])
                           for other in candidates)
        nearest, identity = distances[0]
        if nearest <= 75_000 and (len(distances) == 1 or distances[1][0] > nearest + 2000):
            result.append((row["id"], row["state_code"], identity))
    return result


def upsert(db, table, columns, rows):
    marks = ",".join(["%s"] * len(columns))
    updates = ",".join(f"{column}=incoming.{column}" for column in columns[1:])
    for offset in range(0, len(rows), 1000):
        batch = rows[offset:offset + 1000]
        values = ",".join([f"({marks})"] * len(batch))
        db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES {values} AS incoming "
                   f"ON DUPLICATE KEY UPDATE {updates}", tuple(value for row in batch for value in row))


def retire_stale_geography(db, geo_ids, city_ids):
    db.execute("SELECT city_id FROM citizen_geography_links")
    stale = set(row["city_id"] for row in db.fetchall()) - city_ids
    if stale:
        db.execute("DELETE FROM citizen_geography_links WHERE city_id IN %s", (tuple(sorted(stale)),))
    db.execute("SELECT id FROM citizen_geographies")
    stale = set(row["id"] for row in db.fetchall()) - geo_ids
    if stale:
        db.execute("DELETE FROM citizen_geographies WHERE id IN %s", (tuple(sorted(stale)),))


def install(settings, reader, states, places):
    migrate(settings)
    with transaction(settings) as db:
        db.execute("SELECT GET_LOCK(%s,15) AS acquired", (f"{settings.database}:citizen-geography",))
        if db.fetchone()["acquired"] != 1:
            raise RuntimeError("Could not lock the Citizen geography import")
        upsert(db, "citizen_geography_states", ("code", "name", "latitude", "longitude"), states)
        upsert(db, "citizen_geographies",
               ("id", "state_code", "name", "official_name", "context", "latitude", "longitude", "source"), places)
        links = aliases(db, places)
        upsert(db, "citizen_geography_links", ("city_id", "state_code", "geography_id"), links)
        retire_stale_geography(db, {row[0] for row in places}, {row[0] for row in links})
        db.execute("SELECT COUNT(*) AS count FROM cities")
        historical = db.fetchone()["count"]
        db.execute("SELECT COUNT(*) AS count FROM citizen_geography_links")
        linked = db.fetchone()["count"]
    with connect(settings, database=False) as con, con.cursor() as db:
        for table in GEOGRAPHY_TABLES:
            db.execute(f"GRANT SELECT ON {settings.database}.{table} TO %s@'%%'", (reader,))
    counts = dict(Counter(row[0].split(":")[0] for row in places))
    print(f"{settings.database}: {len(states)} states, {len(places)} authority entries {counts}, "
          f"{linked} of {historical} historical identities linked, {historical - linked} separate")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data/us-geography")
    parser.add_argument("--demo", action="store_true", help="Also populate the existing isolated demonstration schema")
    args = parser.parse_args()
    settings = local_settings()
    root = replace(settings, username="root", password=os.environ["MYSQL_ROOT_PASSWORD"])
    states, places = sources(args.directory)
    install(root, "project_k_app", states, places)
    if args.demo:
        install(replace(root, database=DEMO_DB), DEMO_READER, states, places)


if __name__ == "__main__":
    main()
