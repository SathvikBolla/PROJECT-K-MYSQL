from collections import OrderedDict
from threading import Lock
from time import monotonic
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from backend.database.connection import transaction
from backend.security import auth

router = APIRouter(prefix="/government", tags=["government"])
bearer = HTTPBearer(auto_error=False)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: auth.Identity


class RevisionStatus(BaseModel):
    revision: Optional[int]


class AuditStatus(BaseModel):
    latest_entry: Optional[int]


class LoginLimit:
    def __init__(self):
        self.attempts = OrderedDict()
        self.lock = Lock()

    def check(self, client):
        now = monotonic()
        with self.lock:
            while self.attempts and next(iter(self.attempts.values()))[0] <= now - 60:
                self.attempts.popitem(last=False)
            if client not in self.attempts and len(self.attempts) >= 4096:
                raise HTTPException(429, "Too many sign-in requests", headers={"Retry-After": "60"})
            started, count = self.attempts.get(client, (now, 0))
            if count >= 10:
                raise HTTPException(429, "Too many sign-in requests", headers={"Retry-After": "60"})
            self.attempts[client] = started, count + 1


def unauthorized():
    return HTTPException(401, "Invalid credentials or session", headers={"WWW-Authenticate": "Bearer"})


def current_user(request: Request, token: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    user = auth.session_user(request.app.state.settings, token.credentials if token else None)
    if not user:
        raise unauthorized()
    return user


def require(permission):
    def authorize(user=Depends(current_user)):
        if permission not in auth.ROLE_PERMISSIONS[user["role_code"]]:
            raise HTTPException(403, "Permission denied")
        return user

    return authorize


@router.post("/auth/login", response_model=LoginResponse)
def login(request: Request, credentials: auth.Credentials):
    request.app.state.login_limit.check(request.client.host if request.client else "unknown")
    settings = request.app.state.settings
    result = auth.login(settings, credentials)
    if not result:
        raise unauthorized()
    token, user = result
    return LoginResponse(access_token=token, expires_in=settings.session_minutes * 60, user=user)


@router.get("/auth/session", response_model=auth.Identity)
def session(user=Depends(current_user)):
    return auth.identity(user)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, token=Depends(bearer), user=Depends(current_user)):
    auth.logout(request.app.state.settings, token.credentials, user)
    return Response(status_code=204)


@router.get("/dataset-revision", response_model=RevisionStatus)
def revision(request: Request, _=Depends(require("government:read"))):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT MAX(id) AS revision FROM dataset_revisions")
        return db.fetchone()


@router.get("/audit-status", response_model=AuditStatus)
def audit_status(request: Request, _=Depends(require("government:admin"))):
    with transaction(request.app.state.settings) as db:
        db.execute("SELECT MAX(id) AS latest_entry FROM audit_logs")
        return db.fetchone()
