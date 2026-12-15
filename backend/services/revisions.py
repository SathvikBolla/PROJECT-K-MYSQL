"""Revision and audit writes participate in the caller's transaction."""
import json
from enum import Enum


class ChangeActor(str, Enum):
    SYSTEM = "system"
    ANONYMOUS_LOCAL_DEMO = "anonymous_local_demo"
    ANONYMOUS_PRIVATE_NETWORK = "anonymous_private_network"
    AUTHENTICATED_EDITOR = "authenticated_editor"


def add_revision(db, operation, *, source_name=None, version=None, digest=None):
    db.execute("""INSERT INTO dataset_revisions
        (operation, actor_id, source_name, source_version, source_sha256)
        VALUES (%s, %s, %s, %s, %s)""", (operation, None, source_name, version, digest))
    return db.lastrowid


def add_audit(db, action, entity, *, actor=ChangeActor.SYSTEM, entity_id=None, revision_id=None, details=None):
    payload = {**(details or {}), "actor_kind": actor.value}
    db.execute("""INSERT INTO audit_logs
        (action, entity, actor_id, entity_id, revision_id, details)
        VALUES (%s, %s, %s, %s, %s, %s)""",
               (action, entity, None, entity_id, revision_id, json.dumps(payload)))
