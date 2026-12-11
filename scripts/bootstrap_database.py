"""Provision two local Project K schemas and their dedicated accounts."""
from dataclasses import replace
import os

from backend.config import Settings
from backend.database.connection import connect
from backend.routing.geography import GEOGRAPHY_TABLES


def local_settings():
    settings = Settings.from_env()
    if (settings.host != "127.0.0.1" or settings.database != "project_k_mysql"
            or settings.production or not 1 <= settings.port <= 65535):
        raise SystemExit("Bootstrap targets only the dedicated Project K MySQL on loopback")
    return settings


def main():
    settings = local_settings()
    accounts = {
        "project_k_app": os.getenv("PK_DB_PASSWORD"),
        "project_k_migrator": os.getenv("PK_MIGRATION_PASSWORD"),
        "project_k_test": os.getenv("PK_TEST_DB_PASSWORD"),
    }
    root_password = os.getenv("MYSQL_ROOT_PASSWORD")
    passwords = [root_password, *accounts.values()]
    if any(not password or len(password) < 24 for password in passwords) or len(set(passwords)) != 4:
        raise SystemExit("Set four distinct passwords of at least 24 characters in .env")
    root = replace(settings, username="root", password=root_password)
    with connect(root, database=False) as connection, connection.cursor() as db:
        for schema in ("project_k_mysql", "project_k_mysql_test"):
            db.execute(f"CREATE DATABASE IF NOT EXISTS {schema} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_cs")
        for account, password in accounts.items():
            db.execute("CREATE USER IF NOT EXISTS %s@'%%' IDENTIFIED BY %s", (account, password))
        db.execute("GRANT ALL ON project_k_mysql.* TO 'project_k_migrator'@'%'")
        db.execute("GRANT ALL ON project_k_mysql_test.* TO 'project_k_test'@'%'")
    print("Dedicated operational and test schemas provisioned")


def configure_runtime_grants():
    settings = local_settings()
    root = replace(settings, username="root", password=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    with connect(root, database=False) as connection, connection.cursor() as db:
        tables = ("schema_migrations", "dataset_revisions", "audit_logs", "accidents", "states",
                  "cities", "severity_categories", "locations", "road_extracts", "road_nodes",
                  "road_edges", "road_restrictions", "road_node_barriers", "road_barrier_imports", "routing_location_checks", "ml_model_versions", "ml_fitted_history")
        for table in tables + GEOGRAPHY_TABLES:
            db.execute(f"GRANT SELECT ON project_k_mysql.{table} TO 'project_k_app'@'%'")
        db.execute("REVOKE IF EXISTS INSERT ON project_k_mysql.audit_logs FROM 'project_k_app'@'%'")
        db.execute("REVOKE IF EXISTS SELECT ON project_k_mysql.* FROM 'project_k_app'@'%'")
        db.execute("REVOKE IF EXISTS INSERT, DELETE ON project_k_mysql.government_sessions FROM 'project_k_app'@'%'")
    print("Public runtime SELECT grants applied. Legacy audit and session writes revoked.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-grants", action="store_true")
    if parser.parse_args().runtime_grants:
        configure_runtime_grants()
    else:
        main()
