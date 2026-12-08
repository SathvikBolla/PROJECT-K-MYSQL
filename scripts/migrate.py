"""Apply immutable SQL migrations to a dedicated MySQL schema."""
import hashlib

from backend.config import ROOT
from backend.database.connection import migration_settings, transaction

MIGRATIONS = ROOT / "database/migrations"


def migrate(settings):
    with transaction(settings) as db:
        db.execute("SELECT VERSION() AS version")
        version = db.fetchone()["version"]
        if "mariadb" in version.lower() or int(version.split(".")[0]) < 8:
            raise RuntimeError("MySQL 8.4 is required")
        db.execute("SELECT GET_LOCK(%s, 15) AS acquired", (settings.database + ":migrate",))
        if db.fetchone()["acquired"] != 1:
            raise RuntimeError("Could not lock the migration ledger")
        db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            filename VARCHAR(160) PRIMARY KEY, sha256 CHAR(64) NOT NULL,
            applied_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ) ENGINE=InnoDB""")
        db.execute("SELECT filename, sha256 FROM schema_migrations")
        applied = {row["filename"]: row["sha256"] for row in db.fetchall()}
        files = sorted(MIGRATIONS.glob("*.sql"))
        for path in files:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.name in applied and applied[path.name] != digest:
                raise RuntimeError(f"Applied migration changed: {path.name}")
        for path in files:
            if path.name in applied:
                continue
            for statement in path.read_text().split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute("INSERT INTO schema_migrations (filename, sha256) VALUES (%s, %s)",
                       (path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
            db.connection.commit()
            print(f"Applied {path.name}")
        print(f"{settings.database}: {len(files)} migrations verified")


if __name__ == "__main__":
    migrate(migration_settings())
