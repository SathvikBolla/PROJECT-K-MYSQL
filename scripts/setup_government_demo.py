"""Create an isolated local demo from authentic installed data and a bounded road slice."""
from dataclasses import replace
from pathlib import Path
import os
import secrets

from backend.config import ROOT, Settings
from backend.database.connection import connect, transaction
from backend.routing.geography import GEOGRAPHY_TABLES
from backend.routing.store import PILOTS
from scripts.migrate import migrate

DEMO_DB = "project_k_mysql_demo"
DEMO_READER = "project_k_demo_reader"
DEMO_WRITER = "project_k_demo_writer"
SOURCE = "project_k_mysql"
READABLE = ("schema_migrations", "dataset_revisions", "audit_logs", "states", "cities", "severity_categories",
            "accidents", "locations", "road_extracts", "road_nodes", "road_edges", "road_restrictions",
            "road_node_barriers", "road_barrier_imports", "routing_location_checks")
WRITE_UPDATES = {
    "accidents": ("state_code", "city_id", "latitude", "longitude", "severity_code", "description",
                  "occurred_at", "street", "deleted_at", "version", "change_actor", "revision_id"),
    "locations": ("city_id", "name", "latitude", "longitude", "extract_id", "road_node", "snap_distance_m",
                  "active", "deactivated_at", "version", "change_actor", "revision_id"),
    "routing_location_checks": ("input_sha256", "graph_sha256", "anchor_location_id", "road_context", "checked_departure"),
    "dataset_write_lock": ("id",),
}


def writer_grants(db, schema, user):
    if schema not in {SOURCE, DEMO_DB, "project_k_mysql_test"} or not user.replace("_", "").isalnum():
        raise ValueError("Use a Project K schema and dedicated writer name")
    for table in READABLE + ("dataset_write_lock",):
        if table != "audit_logs":
            db.execute(f"GRANT SELECT ON {schema}.{table} TO %s@'%%'", (user,))
    for table in ("accidents", "locations", "dataset_revisions", "audit_logs", "routing_location_checks"):
        db.execute(f"GRANT INSERT ON {schema}.{table} TO %s@'%%'", (user,))
    for table, columns in WRITE_UPDATES.items():
        db.execute(f"GRANT UPDATE ({','.join(columns)}) ON {schema}.{table} TO %s@'%%'", (user,))


def populate(db):
    db.execute("SELECT GET_LOCK(%s,10) AS acquired", (DEMO_DB + ":seed",))
    if db.fetchone()["acquired"] != 1:
        raise RuntimeError("Could not acquire demo setup lock")
    db.execute(f"SELECT EXISTS(SELECT 1 FROM {DEMO_DB}.dataset_revisions) AS seeded")
    if db.fetchone()["seeded"]:
        print("Existing demo kept. No data replaced.")
        return
    for table in ("states", "cities"):
        db.execute(f"INSERT INTO {DEMO_DB}.{table} SELECT * FROM {SOURCE}.{table}")
    db.execute(f"""INSERT INTO {DEMO_DB}.dataset_revisions SELECT r.* FROM {SOURCE}.dataset_revisions r
        WHERE r.operation='historical_import' AND r.actor_id IS NULL""")
    db.execute(f"""INSERT INTO {DEMO_DB}.accidents SELECT a.* FROM {SOURCE}.accidents a
        JOIN {DEMO_DB}.dataset_revisions r ON r.id=a.revision_id
        WHERE a.origin='historical' AND a.deleted_at IS NULL AND a.change_actor IS NULL
          AND a.created_by IS NULL AND a.updated_by IS NULL""")
    print(f"Copied {db.rowcount} unchanged historical records into the isolated demo.")
    db.execute(f"INSERT INTO {DEMO_DB}.road_extracts SELECT * FROM {SOURCE}.road_extracts")
    for (state, city), (bounds, _) in PILOTS.items():
        south, west, north, east = bounds
        db.execute(f"""INSERT INTO {DEMO_DB}.road_nodes SELECT n.*
            FROM {SOURCE}.road_nodes n JOIN {SOURCE}.road_extracts x ON x.id=n.extract_id
            JOIN {SOURCE}.cities c ON c.id=x.city_id
            WHERE c.state_code=%s AND c.name=%s AND n.latitude BETWEEN %s AND %s AND n.longitude BETWEEN %s AND %s""",
                   (state, city, south, north, west, east))
    db.execute(f"""INSERT INTO {DEMO_DB}.road_edges SELECT e.* FROM {DEMO_DB}.road_nodes n
        STRAIGHT_JOIN {SOURCE}.road_edges e ON e.extract_id=n.extract_id AND e.from_node=n.osm_node_id
        STRAIGHT_JOIN {DEMO_DB}.road_nodes b ON b.extract_id=e.extract_id AND b.osm_node_id=e.to_node""")
    db.execute(f"INSERT INTO {DEMO_DB}.road_restrictions SELECT * FROM {SOURCE}.road_restrictions")
    db.execute(f"""INSERT INTO {DEMO_DB}.road_node_barriers SELECT b.* FROM {SOURCE}.road_node_barriers b
        JOIN {DEMO_DB}.road_nodes n ON n.extract_id=b.extract_id AND n.osm_node_id=b.osm_node_id""")
    db.execute(f"""INSERT INTO {DEMO_DB}.road_barrier_imports SELECT x.id,x.source_sha256,COUNT(b.osm_node_id)
        FROM {DEMO_DB}.road_extracts x LEFT JOIN {DEMO_DB}.road_node_barriers b ON b.extract_id=x.id
        GROUP BY x.id,x.source_sha256""")
    db.execute(f"""INSERT INTO {DEMO_DB}.locations SELECT l.* FROM {SOURCE}.locations l
        LEFT JOIN {DEMO_DB}.road_nodes n ON n.extract_id=l.extract_id AND n.osm_node_id=l.road_node
        WHERE l.revision_id IS NULL AND (l.road_node IS NULL OR n.osm_node_id IS NOT NULL)""")
    db.execute(f"""INSERT INTO {DEMO_DB}.routing_location_checks SELECT p.* FROM {SOURCE}.routing_location_checks p
        JOIN {DEMO_DB}.locations l ON l.id=p.location_id
        JOIN {DEMO_DB}.locations anchor ON anchor.id=p.anchor_location_id""")


def setup():
    settings = Settings.from_env()
    if (settings.database, settings.host, settings.production) != (SOURCE, "127.0.0.1", False):
        raise SystemExit("Run this initializer from the base local Project K environment.")
    envfile = ROOT / ".env.phase3-demo"
    if not envfile.exists():
        fd = os.open(envfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(f"PK_DB_NAME={DEMO_DB}\nPK_DB_USER={DEMO_READER}\nPK_DB_PASSWORD={secrets.token_urlsafe(36)}\n"
                      f"PK_WRITER_USER={DEMO_WRITER}\nPK_WRITER_PASSWORD={secrets.token_urlsafe(36)}\n"
                      "PK_WRITE_MODE=local-demo\nPK_WRITE_ORIGIN=http://127.0.0.1:8019\n")
    from dotenv import dotenv_values
    env = dotenv_values(envfile)
    if env.get("PK_DB_NAME") != DEMO_DB or env.get("PK_DB_USER") != DEMO_READER or env.get("PK_WRITER_USER") != DEMO_WRITER:
        raise SystemExit("The demo settings file is not configured for the isolated schema.")
    root = replace(settings, username="root", password=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    with connect(root, database=False) as con, con.cursor() as db:
        db.execute(f"CREATE DATABASE IF NOT EXISTS {DEMO_DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_cs")
        for user, password in ((DEMO_READER, env["PK_DB_PASSWORD"]), (DEMO_WRITER, env["PK_WRITER_PASSWORD"])):
            db.execute("CREATE USER IF NOT EXISTS %s@'%%' IDENTIFIED BY %s", (user, password))
    migrate(replace(root, database=DEMO_DB))
    with transaction(root) as db:
        populate(db)
    with connect(root, database=False) as con, con.cursor() as db:
        for table in READABLE + GEOGRAPHY_TABLES + ("ml_model_versions", "ml_fitted_history"):
            db.execute(f"GRANT SELECT ON {DEMO_DB}.{table} TO %s@'%%'", (DEMO_READER,))
        writer_grants(db, DEMO_DB, DEMO_WRITER)
    print("Isolated demo credentials are available in .env.phase3-demo (mode 0600).")


if __name__ == "__main__":
    setup()
