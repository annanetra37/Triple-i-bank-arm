"""Request dependencies: DB session with audit context, current user, access checks."""

from __future__ import annotations

import logging
import uuid
from urllib.parse import unquote

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from .config import get_settings
from .db import SessionLocal
from .models import Engagement, EngagementMember, User
from .security import MEMBER_SCOPED, PERMISSIONS, REQUIRES_2FA, bank_tenants, decode_claims, role_names, session_revoked

log = logging.getLogger("emt")
bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def get_db(request: Request):
    session = SessionLocal()
    reason = request.headers.get("x-reason")
    audit.set_context(
        session,
        audit.AuditContext(
            ip=client_ip(request),
            request_id=getattr(request.state, "request_id", None),
            reason=unquote(reason) if reason else None,
        ),
    )
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(401, "Not authenticated")
    try:
        uid, iat = decode_claims(creds.credentials)
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    user = db.get(User, uid)
    if user is None or user.archived_at is not None:
        raise HTTPException(401, "User not found")
    if session_revoked(user, iat):
        raise HTTPException(401, "Signed out by an administrator")
    ctx = audit.get_context(db)
    ctx.user_id = user.id
    ctx.user_email = user.email
    ctx.role = ",".join(sorted(role_names(user)))
    request.state.user_id = str(user.id)
    # Admin and Lead reviewer must switch on two-factor before doing anything else (US-1.1).
    if (get_settings().enforce_2fa and not user.totp_enabled and role_names(user) & REQUIRES_2FA
            and request.url.path not in TWO_FACTOR_SETUP_PATHS):
        raise HTTPException(403, "two_factor_setup_required")
    return user


TWO_FACTOR_SETUP_PATHS = {"/auth/me", "/auth/logout", "/auth/totp/setup", "/auth/totp/enable", "/auth/change-password"}


def has_perm(user: User, perm: str, tenant_id: uuid.UUID | None = None) -> bool:
    allowed = PERMISSIONS[perm]
    for r in user.roles:
        if r.archived_at is not None or r.role not in allowed:
            continue
        if r.tenant_id is not None and tenant_id is not None and r.tenant_id != tenant_id:
            continue
        if r.tenant_id is not None and tenant_id is None and perm not in ("view_results",):
            continue
        return True
    return False


def forbid(db: Session, user: User, perm: str, obj_desc: str = ""):
    """Return 403 and log it (US-1.3). The log row is committed separately so a rollback keeps it."""
    log.warning("403 user=%s perm=%s %s", user.email, perm, obj_desc)
    s2 = SessionLocal()
    try:
        ctx = audit.get_context(db)
        audit.set_context(s2, ctx)
        audit.log(s2, "forbidden", object_type="permission", object_code=perm, new_value={"target": obj_desc})
        s2.commit()
    finally:
        s2.close()
    raise HTTPException(403, f"You do not have permission: {perm}")


def require(db: Session, user: User, perm: str, tenant_id: uuid.UUID | None = None):
    if not has_perm(user, perm, tenant_id):
        forbid(db, user, perm, str(tenant_id or ""))


def can_see_engagement(db: Session, user: User, eng: Engagement) -> bool:
    roles = role_names(user)
    if roles & {"admin", "auditor", "library_admin"}:
        return True
    if eng.tenant_id in bank_tenants(user):
        return True
    if roles & MEMBER_SCOPED:
        member = db.execute(
            select(EngagementMember.id).where(
                EngagementMember.engagement_id == eng.id,
                EngagementMember.user_id == user.id,
                EngagementMember.archived_at.is_(None),
            )
        ).first()
        return member is not None
    return False


def engagement_for(db: Session, user: User, engagement_id: uuid.UUID, perm: str = "view_results") -> Engagement:
    eng = db.get(Engagement, engagement_id)
    if eng is None or eng.archived_at is not None:
        raise HTTPException(404, "Engagement not found")
    if not can_see_engagement(db, user, eng):
        # Same answer as "not found" so other banks' engagements are not revealed.
        forbid(db, user, "engagement_access", str(engagement_id))
    require(db, user, perm, eng.tenant_id)
    ctx = audit.get_context(db)
    ctx.extra["engagement_id"] = eng.id
    return eng


def bank_only(user: User) -> bool:
    roles = role_names(user)
    return bool(roles) and roles <= {"bank_coordinator", "bank_risk_owner"}
