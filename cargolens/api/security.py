"""Authentication, session revocation, CSRF protection and role-based access.

  * Passwords: bcrypt hashes; plaintext is never stored.
  * Sessions: a signed JWT (with a unique id) in an httpOnly, SameSite=Strict cookie, marked Secure
    in production. JavaScript cannot read it, which limits token theft by XSS. Logout records the
    token id as revoked, so the cookie is dead even if copied.
  * CSRF: every state-changing request must carry the custom header X-CargoLens-CSRF. Browsers
    will not send a custom header cross-site without a CORS preflight, which this API never
    approves. That adds to SameSite=Strict (defence in depth).
  * Roles: officer (screen and decide), supervisor (plus dashboard and audit), auditor
    (read-only plus audit-chain verification).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .config import get_settings
from .db import RevokedToken, get_db

COOKIE = "cargolens_session"
CSRF_HEADER = "X-CargoLens-CSRF"
ROLES = ("officer", "supervisor", "auditor")


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


# A fixed dummy hash lets unknown usernames take as long to reject as wrong passwords, so
# response timing does not reveal which usernames exist.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(rounds=12)).decode()


def verify_or_dummy(pw: str, hashed: str | None) -> bool:
    if hashed is None:
        verify_password(pw, _DUMMY_HASH)
        return False
    return verify_password(pw, hashed)


def make_token(username: str, role: str, display_name: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": username, "role": role, "name": display_name, "iat": now, "jti": secrets.token_hex(16),
                       "exp": now + timedelta(minutes=s.token_minutes)}, s.secret, algorithm="HS256")


def decode(token: str) -> dict:
    return jwt.decode(token, get_settings().secret, algorithms=["HS256"], options={"require": ["exp", "jti", "sub"]})


def current_user(cargolens_session: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> dict:
    if not cargolens_session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        claims = decode(cargolens_session)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid")
    if db.get(RevokedToken, claims["jti"]) is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended")
    return {"username": claims["sub"], "role": claims["role"], "name": claims["name"],
            "jti": claims["jti"], "exp": claims["exp"]}


def csrf(x_cargolens_csrf: str | None = Header(default=None)) -> None:
    if x_cargolens_csrf != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header")


def require(*roles: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {' or '.join(roles)}")
        return user
    return dep
