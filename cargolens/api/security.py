"""Authentication and role-based access.

  * Passwords: bcrypt hashes; plaintext is never stored.
  * Sessions: a signed JWT in an httpOnly, SameSite=Strict cookie. JavaScript cannot read it,
    which limits token theft by XSS, and scan images load without exposing tokens.
  * Roles: officer (screen and decide), supervisor (plus dashboard and team view), auditor
    (read-only plus audit-chain verification).
Phase 4 adds rate limiting, HTTPS-only cookies and AWS-side controls.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Cookie, Depends, HTTPException, status

from .config import get_settings

COOKIE = "cargolens_session"
ROLES = ("officer", "supervisor", "auditor")


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(username: str, role: str, display_name: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": username, "role": role, "name": display_name, "iat": now,
                       "exp": now + timedelta(minutes=s.token_minutes)}, s.secret, algorithm="HS256")


def current_user(cargolens_session: str | None = Cookie(default=None)) -> dict:
    if not cargolens_session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        claims = jwt.decode(cargolens_session, get_settings().secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid")
    return {"username": claims["sub"], "role": claims["role"], "name": claims["name"]}


def require(*roles: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {' or '.join(roles)}")
        return user
    return dep
