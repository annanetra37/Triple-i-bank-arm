from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..db import SessionLocal
from ..deps import current_user, get_db
from ..models import Tenant, User
from ..security import (
    REQUIRES_2FA,
    decode_token,
    hash_password,
    make_token,
    new_totp_secret,
    role_names,
    verify_password,
    verify_totp,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str
    totp: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class TotpIn(BaseModel):
    code: str


def _log_separately(db: Session, action: str, user: User | None, email: str, detail: dict):
    """Failed logins must be recorded even though the request then fails."""
    s2 = SessionLocal()
    try:
        ctx = audit.get_context(db)
        audit.set_context(s2, audit.AuditContext(user_id=user.id if user else None, user_email=email,
                                                  ip=ctx.ip, request_id=ctx.request_id))
        audit.log(s2, action, object_type="user", object_id=str(user.id) if user else None,
                  object_code=email, new_value=detail)
        if user is not None:
            u = s2.get(User, user.id)
            u.failed_logins = user.failed_logins
            u.locked_until = user.locked_until
        s2.commit()
    finally:
        s2.close()


def user_payload(db: Session, user: User) -> dict:
    tenants = {t.id: t for t in db.execute(select(Tenant)).scalars()}
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "timezone": user.timezone,
        "totp_enabled": user.totp_enabled,
        "roles": [
            {"role": r.role, "tenant_id": str(r.tenant_id) if r.tenant_id else None,
             "tenant_name": tenants[r.tenant_id].name if r.tenant_id in tenants else None}
            for r in user.roles if r.archived_at is None
        ],
        "needs_2fa_setup": bool(role_names(user) & REQUIRES_2FA) and not user.totp_enabled,
    }


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    s = get_settings()
    email = body.email.strip().lower()
    user = db.execute(select(User).where(func.lower(User.email) == email, User.archived_at.is_(None))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if user and user.locked_until and user.locked_until > now:
        _log_separately(db, "login_failed", user, email, {"why": "locked"})
        raise HTTPException(423, "Account locked after repeated failures. Try again later or ask an admin.")
    if user is None or not verify_password(body.password, user.password_hash):
        if user:
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= s.max_failed_logins:
                user.locked_until = now + timedelta(minutes=s.lockout_minutes)
        _log_separately(db, "login_failed", user, email, {"why": "bad credentials"})
        raise HTTPException(401, "Wrong email or password")
    if user.totp_enabled:
        if not body.totp:
            raise HTTPException(401, "two_factor_required")
        if not verify_totp(user.totp_secret, body.totp):
            _log_separately(db, "login_failed", user, email, {"why": "bad 2FA code"})
            raise HTTPException(401, "Wrong two-factor code")
    user.failed_logins = 0
    user.locked_until = None
    ctx = audit.get_context(db)
    ctx.user_id, ctx.user_email = user.id, user.email
    audit.log(db, "login", user)
    return {"access_token": make_token(user.id), "refresh_token": make_token(user.id, "refresh"),
            "user": user_payload(db, user)}


@router.post("/refresh")
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        uid = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid refresh token")
    user = db.get(User, uid)
    if not user or user.archived_at:
        raise HTTPException(401, "User not found")
    return {"access_token": make_token(user.id), "refresh_token": make_token(user.id, "refresh")}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_payload(db, user)


@router.post("/logout")
def logout(user: User = Depends(current_user), db: Session = Depends(get_db)):
    audit.log(db, "logout", user)
    return {"ok": True}


@router.post("/change-password")
def change_password(body: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    if len(body.new_password) < 10:
        raise HTTPException(422, "Use at least 10 characters")
    user.password_hash = hash_password(body.new_password)
    audit.log(db, "password_change", user)
    return {"ok": True}


@router.post("/totp/setup")
def totp_setup(user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.totp_secret = new_totp_secret()
    user.totp_enabled = False
    uri = pyotp.TOTP(user.totp_secret).provisioning_uri(name=user.email, issuer_name="ESG Materiality Toolkit")
    return {"secret": user.totp_secret, "otpauth_uri": uri}


@router.post("/totp/enable")
def totp_enable(body: TotpIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_secret or not verify_totp(user.totp_secret, body.code):
        raise HTTPException(400, "Code does not match. Check the time on your phone and retry.")
    user.totp_enabled = True
    audit.log(db, "two_factor_enabled", user)
    return {"ok": True}
