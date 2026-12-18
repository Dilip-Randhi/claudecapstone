"""Auth for the API (T18): seeded bcrypt users from settings, JWT access tokens, role ordering viewer < approver < admin."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, Request

from backend.api.problems import Problem
from posrecon.config import Settings

ROLES = ("viewer", "approver", "admin")
ALGORITHM = "HS256"


@dataclass(frozen=True, slots=True)
class User:
    username: str
    role: str


def _users(settings: Settings) -> dict[str, tuple[str, str]]:
    try:
        raw = json.loads(settings.api_users.get_secret_value() or "[]")
        return {
            str(u["username"]): (str(u["password_hash"]), str(u["role"]))
            for u in raw
            if u.get("role") in ROLES
        }
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}


def authenticate(settings: Settings, username: str, password: str) -> User | None:
    known = _users(settings).get(username)
    # always run a hash check so unknown users and wrong passwords take similar time
    stored = known[0] if known else bcrypt.hashpw(b"x", bcrypt.gensalt(4)).decode()
    try:
        ok = bcrypt.checkpw(password.encode()[:72], stored.encode())
    except ValueError:
        ok = False
    return User(username, known[1]) if (ok and known) else None


def issue_token(settings: Settings, user: User, now: datetime | None = None) -> tuple[str, int]:
    key = settings.jwt_signing_key.get_secret_value()
    if not key:
        raise Problem(503, "unavailable", "JWT signing key is not configured")
    ttl = timedelta(minutes=settings.jwt_access_token_minutes)
    exp = (now or datetime.now(UTC)) + ttl  # token lifetime only; business time never uses this
    token = jwt.encode(
        {"sub": user.username, "role": user.role, "exp": exp}, key, algorithm=ALGORITHM
    )
    return token, int(ttl.total_seconds())


def current_user(request: Request) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise Problem(401, "unauthorized", "missing bearer token")
    settings: Settings = request.app.state.settings
    try:
        claims = jwt.decode(
            header[7:], settings.jwt_signing_key.get_secret_value(), algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "role"]},
        )  # fmt: skip
    except jwt.PyJWTError:
        raise Problem(401, "unauthorized", "invalid or expired token") from None
    if claims["role"] not in ROLES:
        raise Problem(401, "unauthorized", "invalid token role")
    return User(str(claims["sub"]), str(claims["role"]))


def require(role: str):  # type: ignore[no-untyped-def]
    """Dependency factory: the caller must have at least ``role``."""

    def dep(user: Annotated[User, Depends(current_user)]) -> User:
        if ROLES.index(user.role) < ROLES.index(role):
            raise Problem(403, "forbidden", f"{role} role required")
        return user

    return dep
