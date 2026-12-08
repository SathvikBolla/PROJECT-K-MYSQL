from typing import Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend.database.connection import transaction

router = APIRouter(prefix="/government", tags=["government"])


class RevisionStatus(BaseModel):
    revision: Optional[int]


class AuditStatus(BaseModel):
    latest_entry: Optional[int]


@router.get("/dataset-revision", response_model=RevisionStatus)
def revision(request: Request):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT MAX(id) AS revision FROM dataset_revisions")
        return db.fetchone()


@router.get("/audit-status", response_model=AuditStatus)
def audit_status(request: Request):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT MAX(id) AS latest_entry FROM audit_logs")
        return db.fetchone()
