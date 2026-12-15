"""Password-gated, in-memory editor sessions for the public HTTPS tunnel."""
from collections import deque
from dataclasses import dataclass
from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_urlsafe
from threading import Lock
from time import monotonic, time
import re

from fastapi import HTTPException

COOKIE = "__Host-project-k-editor"
SESSION_SECONDS = 3600
FAILURE_WINDOW_SECONDS = 300
MAX_FAILURES = 8
MAX_SESSIONS = 32


def password_digest(password: str, salt: bytes) -> str:
    value = scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt:16384:8:1:{salt.hex()}:{value.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, n, r, p, salt_hex, expected_hex = stored.split(":")
        if (algorithm, n, r, p) != ("scrypt", "16384", "8", "1"):
            return False
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(expected_hex)
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return compare_digest(actual, expected)
    except (ValueError, UnicodeError):
        return False


@dataclass
class Session:
    csrf: str
    expires: float


class EditorSessions:
    def __init__(self, password_hash: str, origin: str):
        if not password_hash or not origin.startswith("https://"):
            raise ValueError("Editor sessions require a password hash and HTTPS origin")
        self.password_hash = password_hash
        self.origin = origin
        self.lock = Lock()
        self.sessions: dict[bytes, Session] = {}
        self.failures: deque[float] = deque()

    def same_origin(self, request) -> bool:
        origins = request.headers.getlist("origin")
        return origins == [self.origin] and request.headers.get("sec-fetch-site") != "cross-site"

    def login(self, request, password: str) -> tuple[str, Session]:
        if not self.same_origin(request):
            raise HTTPException(403, "Editor sign-in requires the configured HTTPS origin.")
        with self.lock:
            now = monotonic()
            while self.failures and self.failures[0] <= now - FAILURE_WINDOW_SECONDS:
                self.failures.popleft()
            if len(self.failures) >= MAX_FAILURES:
                raise HTTPException(429, "Too many sign-in attempts. Try again later.", headers={"Retry-After": "300"})
            if not verify_password(password, self.password_hash):
                self.failures.append(monotonic())
                raise HTTPException(401, "Editor password was not accepted.")
            token = token_urlsafe(32)
            session = Session(csrf=token_urlsafe(32), expires=time() + SESSION_SECONDS)
            self.failures.clear()
            self._prune(time())
            if len(self.sessions) >= MAX_SESSIONS:
                oldest = min(self.sessions, key=lambda key: self.sessions[key].expires)
                del self.sessions[oldest]
            self.sessions[sha256(token.encode("ascii")).digest()] = session
        return token, session

    def _prune(self, now: float):
        for key, session in list(self.sessions.items()):
            if session.expires <= now:
                del self.sessions[key]

    def current(self, request, *, csrf: bool = False) -> Session | None:
        token = request.cookies.get(COOKIE, "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        key = sha256(token.encode("ascii")).digest()
        with self.lock:
            self._prune(time())
            session = self.sessions.get(key)
        if session is None:
            return None
        if csrf and (not self.same_origin(request) or not compare_digest(
                request.headers.get("x-csrf-token", ""), session.csrf)):
            return None
        return session

    def logout(self, request):
        session = self.current(request, csrf=True)
        if session is None:
            raise HTTPException(403, "An active editor session and CSRF token are required.")
        token = request.cookies[COOKIE]
        with self.lock:
            self.sessions.pop(sha256(token.encode("ascii")).digest(), None)


def session_payload(session: Session | None) -> dict:
    return {"available": True, "authenticated": session is not None,
            "csrf_token": session.csrf if session else None,
            "expires_at": int(session.expires) if session else None}
