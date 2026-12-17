"""Banks (tenants), users and roles (US-1.2, US-1.3)."""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, get_db, require
from ..models import BANK_ROLES, ROLES, RoleAssignment, Tenant, User, utcnow
from ..security import hash_password
from ..util import to_dict
from .auth import user_payload

router = APIRouter(prefix="/admin", tags=["admin"])


class TenantIn(BaseModel):
    code: str
    name: str


class UserIn(BaseModel):
    email: str
    name: str
    password: str | None = None
    role: str
    tenant_id: uuid.UUID | None = None


class RoleIn(BaseModel):
    role: str
    tenant_id: uuid.UUID | None = None


@router.get("/tenants")
def list_tenants(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..security import bank_tenants, role_names

    q = select(Tenant).where(Tenant.archived_at.is_(None)).order_by(Tenant.name)
    rows = db.execute(q).scalars().all()
    if not (role_names(user) - BANK_ROLES):
        mine = bank_tenants(user)
        rows = [t for t in rows if t.id in mine]
    return [to_dict(t, {"loan_mapping"}) for t in rows]


@router.post("/tenants")
def create_tenant(body: TenantIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    code = body.code.strip().upper()
    if db.execute(select(Tenant).where(Tenant.code == code)).first():
        raise HTTPException(409, "A bank with this code exists")
    t = Tenant(code=code, name=body.name.strip())
    db.add(t)
    db.flush()
    return to_dict(t)


@router.get("/users")
def list_users(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    users = db.execute(select(User).where(User.archived_at.is_(None)).order_by(User.email)).scalars().all()
    return [user_payload(db, u) | {"locked": bool(u.locked_until and u.locked_until > utcnow())} for u in users]


@router.get("/directory")
def directory(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Minimal user list (name/email/roles) so leads can add team members."""
    require(db, user, "create_engagement")
    users = db.execute(select(User).where(User.archived_at.is_(None)).order_by(User.name)).scalars().all()
    return [{"id": str(u.id), "name": u.name, "email": u.email, "roles": sorted({r.role for r in u.roles})} for u in users]


@router.post("/users")
def create_user(body: UserIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    if body.role not in ROLES:
        raise HTTPException(422, f"Unknown role {body.role}")
    if body.role in BANK_ROLES and not body.tenant_id:
        raise HTTPException(422, "Bank roles need a bank")
    email = body.email.strip().lower()
    if db.execute(select(User).where(User.email == email)).first():
        raise HTTPException(409, "A user with this email exists")
    temp = body.password or secrets.token_urlsafe(12)
    u = User(email=email, name=body.name.strip(), password_hash=hash_password(temp))
    db.add(u)
    db.flush()
    db.add(RoleAssignment(user_id=u.id, role=body.role, tenant_id=body.tenant_id if body.role in BANK_ROLES else None))
    db.flush()
    db.refresh(u)
    audit.log(db, "invite", u, new_value={"role": body.role, "tenant_id": str(body.tenant_id) if body.tenant_id else None})
    return user_payload(db, u) | {"temporary_password": None if body.password else temp}


@router.post("/users/{user_id}/roles")
def add_role(user_id: uuid.UUID, body: RoleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    if body.role not in ROLES:
        raise HTTPException(422, "Unknown role")
    if not (audit.get_context(db).reason or "").strip():
        raise HTTPException(422, "A reason is required for role changes")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    db.add(RoleAssignment(user_id=target.id, role=body.role, tenant_id=body.tenant_id if body.role in BANK_ROLES else None))
    db.flush()
    db.refresh(target)
    return user_payload(db, target)


@router.delete("/users/{user_id}/roles/{role}")
def remove_role(user_id: uuid.UUID, role: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    reason = (audit.get_context(db).reason or "").strip()
    if not reason:
        raise HTTPException(422, "A reason is required for role changes")
    ra = db.execute(select(RoleAssignment).where(RoleAssignment.user_id == user_id, RoleAssignment.role == role,
                                                 RoleAssignment.archived_at.is_(None))).scalars().all()
    for r in ra:
        r.archived_at, r.archived_by, r.archive_reason = utcnow(), user.id, reason
    db.flush()
    target = db.get(User, user_id)
    db.refresh(target)
    return user_payload(db, target)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    temp = secrets.token_urlsafe(12)
    target.password_hash = hash_password(temp)
    target.failed_logins, target.locked_until = 0, None
    audit.log(db, "password_reset", target)
    return {"temporary_password": temp}


@router.post("/users/{user_id}/reset-2fa")
def reset_2fa(user_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "manage_users")
    target = db.get(User, user_id)
    target.totp_enabled, target.totp_secret = False, None
    audit.log(db, "two_factor_reset", target)
    return {"ok": True}
