"""Passwords, tokens, two-factor and the role/permission matrix (backlog 0.4, Epic 1)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
import pyotp

from .config import DEV_JWT_SECRET, get_settings
from .models import BANK_ROLES, User

_jwt_secret: str | None = None


def jwt_secret() -> str:
    """JWT_SECRET if set; else, on a deployment, a random secret generated once and stored in the
    database (shared by api and worker, survives restarts); else a fixed development secret."""
    global _jwt_secret
    if _jwt_secret:
        return _jwt_secret
    s = get_settings()
    if s.jwt_secret:
        _jwt_secret = s.jwt_secret.strip()
    elif not s.deployed:
        _jwt_secret = DEV_JWT_SECRET
    else:
        import secrets

        from sqlalchemy import text

        from .db import engine
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO app_secrets (name, value, created_at) VALUES ('jwt_secret', :v, now()) "
                     "ON CONFLICT (name) DO NOTHING"),
                {"v": secrets.token_urlsafe(64)},
            )
            _jwt_secret = conn.execute(text("SELECT value FROM app_secrets WHERE name = 'jwt_secret'")).scalar_one()
    return _jwt_secret


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8")[:72], bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8")[:72], hashed.encode())
    except ValueError:
        return False


def make_token(user_id: uuid.UUID, kind: str = "access") -> str:
    s = get_settings()
    delta = timedelta(minutes=s.access_token_minutes) if kind == "access" else timedelta(days=s.refresh_token_days)
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "typ": kind, "iat": now, "exp": now + delta}, jwt_secret(), algorithm="HS256")


def decode_token(token: str, kind: str = "access") -> uuid.UUID:
    return decode_claims(token, kind)[0]


def decode_claims(token: str, kind: str = "access") -> tuple[uuid.UUID, int]:
    """(user id, issued-at seconds) of a valid token of this kind."""
    data = jwt.decode(token, jwt_secret(), algorithms=["HS256"])
    if data.get("typ") != kind:
        raise jwt.InvalidTokenError("wrong token type")
    return uuid.UUID(data["sub"]), int(data.get("iat") or 0)


def session_revoked(user, issued_at: int) -> bool:
    """True if the user was signed out everywhere after this token was issued."""
    r = getattr(user, "sessions_revoked_at", None)
    return r is not None and issued_at < int(r.timestamp())


def new_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


# Permission matrix (0.4). Value: set of roles; bank roles are limited to their own bank.
PERMISSIONS: dict[str, set[str]] = {
    "manage_users": {"admin"},
    "edit_library": {"library_admin"},
    "create_engagement": {"admin", "lead_reviewer"},
    "edit_inputs": {"lead_reviewer", "consultant"},
    "upload_documents": {"lead_reviewer", "consultant", "bank_coordinator"},
    "run_engine": {"lead_reviewer", "consultant"},
    "approve_steps": {"lead_reviewer"},
    "record_decisions": {"lead_reviewer", "consultant", "bank_risk_owner"},
    "export": {"lead_reviewer"},
    "view_results": {"admin", "lead_reviewer", "consultant", "bank_coordinator", "bank_risk_owner", "auditor", "library_admin"},
    "view_audit": {"admin", "lead_reviewer", "consultant", "auditor"},
    "view_library": {"admin", "library_admin", "lead_reviewer", "consultant", "auditor"},
}
# Roles that only see engagements they are members of (US-1.4)
MEMBER_SCOPED = {"consultant", "lead_reviewer"}
REQUIRES_2FA = {"admin", "lead_reviewer"}


def role_names(user: User) -> set[str]:
    return {r.role for r in user.roles if r.archived_at is None}


def bank_tenants(user: User) -> set[uuid.UUID]:
    return {r.tenant_id for r in user.roles if r.role in BANK_ROLES and r.tenant_id and r.archived_at is None}


def is_bank_user(user: User) -> bool:
    roles = role_names(user)
    return bool(roles) and roles <= BANK_ROLES
