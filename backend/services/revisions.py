"""Revision and audit writes participate in the caller's transaction."""
import json


def add_revision(db, operation, *, actor_id=None, source_name=None, version=None, digest=None):
    db.execute("""INSERT INTO dataset_revisions
        (operation, actor_id, source_name, source_version, source_sha256)
        VALUES (%s, %s, %s, %s, %s)""", (operation, actor_id, source_name, version, digest))
    return db.lastrowid


def add_audit(db, action, entity, *, actor_id=None, entity_id=None, revision_id=None, details=None):
    db.execute("""INSERT INTO audit_logs
        (action, entity, actor_id, entity_id, revision_id, details)
        VALUES (%s, %s, %s, %s, %s, %s)""",
               (action, entity, actor_id, entity_id, revision_id, json.dumps(details or {})))
