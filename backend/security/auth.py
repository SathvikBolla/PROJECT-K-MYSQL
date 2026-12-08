import hashlib
import re
import secrets
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import BaseModel, Field

from backend.database.connection import transaction
from backend.services.revisions import add_audit

Role = Literal["viewer", "editor", "administrator"]
ROLE_PERMISSIONS = {
    "viewer": ("government:read",),
    "editor": ("government:read", "accidents:write"),
    "administrator": ("government:read", "accidents:write", "government:admin"),
}
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256, repr=False)


class Identity(BaseModel):
    username: str
    role: Role
    permissions: tuple[str, ...]


def identity(row):
    role = row["role_code"]
    return Identity(username=row["username"], role=role, permissions=ROLE_PERMISSIONS[role])


def digest(token):
    return hashlib.sha256(token.encode("ascii")).digest()


def login(settings, credentials):
    username = credentials.username.strip().lower()
    with transaction(settings) as db:
        db.execute("""SELECT id, username, role_code, active, password_hash
                      FROM government_users WHERE username=%s""", (username,))
        user = db.fetchone()
        try:
            matches = PASSWORDS.verify(user["password_hash"] if user else DUMMY_HASH, credentials.password)
        except (VerificationError, InvalidHashError):
            matches = False
        if not (matches and user and user["active"]):
            return None
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM government_sessions WHERE expires_at <= UTC_TIMESTAMP(6)")
        db.execute("""INSERT INTO government_sessions (token_hash, user_id, expires_at)
                      VALUES (%s, %s, TIMESTAMPADD(MINUTE, %s, UTC_TIMESTAMP(6)))""",
                   (digest(token), user["id"], settings.session_minutes))
        add_audit(db, "login", "government_user", actor_id=user["id"], entity_id=str(user["id"]))
        return token, identity(user)


def session_user(settings, token):
    if not token or not TOKEN.fullmatch(token):
        return None
    with transaction(settings) as db:
        db.execute("""SELECT u.id, u.username, u.role_code
                      FROM government_sessions s JOIN government_users u ON u.id=s.user_id
                      WHERE s.token_hash=%s AND s.expires_at>UTC_TIMESTAMP(6) AND u.active=1""",
                   (digest(token),))
        return db.fetchone()


def logout(settings, token, user):
    with transaction(settings) as db:
        db.execute("DELETE FROM government_sessions WHERE token_hash=%s", (digest(token),))
        if db.rowcount:
            add_audit(db, "logout", "government_user", actor_id=user["id"], entity_id=str(user["id"]))
