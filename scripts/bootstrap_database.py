"""Provision two local Project K schemas and their dedicated accounts."""
from dataclasses import replace
import os

from backend.config import Settings
from backend.database.connection import connect


def main():
    settings = Settings.from_env()
    if settings.host != "127.0.0.1" or settings.port != 33306 or settings.production:
        raise SystemExit("Bootstrap targets the dedicated local Docker instance on 127.0.0.1:33306")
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
        db.execute("GRANT SELECT ON project_k_mysql.* TO 'project_k_app'@'%'")
    print("Dedicated operational and test schemas provisioned")


def grant_runtime_writes():
    settings = Settings.from_env()
    if settings.host != "127.0.0.1" or settings.port != 33306 or settings.production:
        raise SystemExit("Runtime grant helper targets the dedicated local MySQL instance")
    root = replace(settings, username="root", password=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    with connect(root, database=False) as connection, connection.cursor() as db:
        db.execute("GRANT INSERT, DELETE ON project_k_mysql.government_sessions TO 'project_k_app'@'%'")
        db.execute("GRANT INSERT ON project_k_mysql.audit_logs TO 'project_k_app'@'%'")
    print("Runtime session and audit grants applied")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-grants", action="store_true")
    if parser.parse_args().runtime_grants:
        grant_runtime_writes()
    else:
        main()
