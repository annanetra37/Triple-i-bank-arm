"""Audit log screen, CSV export, object history, chain verification (US-2.5, 2.6, 2.3)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import can_see_engagement, current_user, get_db, require
from ..models import AuditEvent, Engagement, User
from ..security import role_names

router = APIRouter(prefix="/audit", tags=["audit"])


def _payload(e: AuditEvent) -> dict:
    return {
        "id": str(e.id), "seq": e.seq, "ts": e.ts.isoformat(), "tenant_id": str(e.tenant_id) if e.tenant_id else None,
        "engagement_id": str(e.engagement_id) if e.engagement_id else None, "user_email": e.user_email,
        "role": e.role, "ip": e.ip, "request_id": e.request_id, "action": e.action, "object_type": e.object_type,
        "object_id": e.object_id, "object_code": e.object_code, "field": e.field, "old_value": e.old_value,
        "new_value": e.new_value, "reason": e.reason, "hash": e.hash,
    }


def _query(db: Session, user: User, engagement_id, tenant_id, user_email, object_type, object_id, action,
           date_from, date_to, request_id=None):
    require(db, user, "view_audit")
    q = select(AuditEvent)
    if engagement_id:
        eng = db.get(Engagement, engagement_id)
        if eng is None or not can_see_engagement(db, user, eng):
            raise HTTPException(404, "Engagement not found")
        q = q.where(AuditEvent.engagement_id == engagement_id)
    elif not (role_names(user) & {"admin", "auditor"}):
        raise HTTPException(422, "Choose an engagement")
    if tenant_id:
        q = q.where(AuditEvent.tenant_id == tenant_id)
    if user_email:
        q = q.where(AuditEvent.user_email.ilike(f"%{user_email}%"))
    if object_type:
        q = q.where(AuditEvent.object_type == object_type)
    if object_id:
        q = q.where(AuditEvent.object_id == object_id)
    if action:
        q = q.where(AuditEvent.action == action)
    if request_id:
        q = q.where(AuditEvent.request_id == request_id)
    if date_from:
        q = q.where(AuditEvent.ts >= date_from)
    if date_to:
        q = q.where(AuditEvent.ts <= date_to)
    return q.order_by(AuditEvent.seq.desc())


@router.get("")
def list_events(engagement_id: uuid.UUID | None = None, tenant_id: uuid.UUID | None = None,
                user_email: str | None = None, object_type: str | None = None, object_id: str | None = None,
                action: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
                request_id: str | None = None, limit: int = 200, offset: int = 0, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    q = _query(db, user, engagement_id, tenant_id, user_email, object_type, object_id, action, date_from, date_to,
               request_id)
    rows = db.execute(q.limit(min(limit, 1000)).offset(offset)).scalars().all()
    return [_payload(e) for e in rows]


@router.get("/export.csv")
def export_csv(engagement_id: uuid.UUID | None = None, tenant_id: uuid.UUID | None = None,
               user_email: str | None = None, object_type: str | None = None, object_id: str | None = None,
               action: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = _query(db, user, engagement_id, tenant_id, user_email, object_type, object_id, action, date_from, date_to)
    buf = io.StringIO()
    cols = ["seq", "ts", "user_email", "role", "ip", "request_id", "action", "object_type", "object_code", "object_id",
            "field", "old_value", "new_value", "reason", "engagement_id", "tenant_id", "hash"]
    w = csv.writer(buf)
    w.writerow(cols)
    n = 0
    for e in db.execute(q).scalars().yield_per(1000):
        p = _payload(e)
        w.writerow([json.dumps(p[c], ensure_ascii=False) if isinstance(p[c], (dict, list)) else p[c] for c in cols])
        n += 1
    audit.log(db, "export", object_type="audit_log", engagement_id=engagement_id,
              new_value={"rows": n, "filters": {"action": action, "object_type": object_type, "user": user_email}})
    return StreamingResponse(io.BytesIO(buf.getvalue().encode("utf-8-sig")), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="emt_audit_log.csv"'})


@router.get("/history/{object_id}")
def history(object_id: str, field: str | None = None, user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    """History tab for any record (US-2.5)."""
    q = select(AuditEvent).where(AuditEvent.object_id == object_id)
    if field:
        q = q.where(AuditEvent.field == field)
    rows = db.execute(q.order_by(AuditEvent.seq.desc()).limit(500)).scalars().all()
    if rows and rows[0].engagement_id:
        eng = db.get(Engagement, rows[0].engagement_id)
        if not can_see_engagement(db, user, eng):
            raise HTTPException(404, "Not found")
    return [_payload(e) for e in rows]


@router.get("/verify")
def verify(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "view_audit")
    return audit.verify_chain(db)
