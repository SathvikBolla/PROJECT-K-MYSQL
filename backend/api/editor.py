"""Publicly reachable sign-in; only sessions can mutate data or predict."""
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.security.editor_auth import COOKIE, SESSION_SECONDS, session_payload

router = APIRouter(prefix="/editor", tags=["editor"])


class PasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class SessionStatus(BaseModel):
    available: bool
    authenticated: bool
    csrf_token: str | None
    expires_at: int | None


def service(request: Request):
    result = request.app.state.editor_auth
    if result is None:
        raise HTTPException(404, "Editor access is unavailable in this profile.")
    return result


@router.get("/session", response_model=SessionStatus)
def status(request: Request):
    editor = request.app.state.editor_auth
    return session_payload(editor.current(request)) if editor else {
        "available": False, "authenticated": False, "csrf_token": None, "expires_at": None}


@router.post("/login", response_model=SessionStatus)
def login(request: Request, body: PasswordRequest, response: Response):
    token, session = service(request).login(request, body.password)
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True,
                        samesite="strict", path="/")
    return session_payload(session)


@router.post("/logout", response_model=SessionStatus)
def logout(request: Request, response: Response):
    service(request).logout(request)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return session_payload(None)
