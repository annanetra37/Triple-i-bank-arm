"""Reminders to the bank for overdue information requests (US-5.8).

A request is overdue when it is Requested or Partially received and its due date has passed. The
bank's coordinators (and the bank owner, if an email address is given there) get one email per
engagement listing their overdue requests, at most once every REMINDER_EVERY_DAYS days per request.
Each reminder is recorded in the audit log, which is also how the interval is enforced.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, mailer
from .models import AuditEvent, Document, Engagement, RoleAssignment, User, utcnow

log = logging.getLogger("emt.reminders")
OPEN = ("Requested", "Partially received")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EVERY_DAYS = 7


def overdue(db: Session, eng: Engagement) -> list[Document]:
    now = utcnow()
    return list(db.execute(select(Document).where(
        Document.engagement_id == eng.id, Document.archived_at.is_(None), Document.status.in_(OPEN),
        Document.due_at.is_not(None), Document.due_at < now).order_by(Document.due_at)).scalars())


def _bank_recipients(db: Session, eng: Engagement) -> list[str]:
    return sorted(set(db.execute(select(User.email).join(RoleAssignment, RoleAssignment.user_id == User.id).where(
        RoleAssignment.tenant_id == eng.tenant_id, RoleAssignment.role.like("bank_%"),
        RoleAssignment.archived_at.is_(None), User.archived_at.is_(None))).scalars()))


def send_for_engagement(db: Session, eng: Engagement, force: bool = False) -> dict:
    docs = overdue(db, eng)
    if not docs:
        return {"engagement": eng.code, "overdue": 0, "reminded": 0, "recipients": []}
    last = dict(db.execute(select(AuditEvent.object_id, func.max(AuditEvent.ts)).where(
        AuditEvent.engagement_id == eng.id, AuditEvent.action == "reminder").group_by(AuditEvent.object_id)).all())
    cutoff = utcnow() - timedelta(days=EVERY_DAYS)
    due = [d for d in docs if force or last.get(str(d.id)) is None or last[str(d.id)] < cutoff]
    if not due:
        return {"engagement": eng.code, "overdue": len(docs), "reminded": 0, "recipients": []}
    rcpts = set(_bank_recipients(db, eng)) | {m.group(0) for d in due for m in [EMAIL.search(d.bank_owner or "")] if m}
    if not rcpts:
        return {"engagement": eng.code, "overdue": len(docs), "reminded": 0, "recipients": []}
    lines = [f"  {d.code}  {d.title}  (due {d.due_at:%d %b %Y}, {d.status})" for d in due]
    sent = mailer.send(sorted(rcpts), f"[{eng.code}] {len(due)} information request(s) overdue",
                       "Hello,\n\nThese information requests for the ESG materiality assessment are past their due "
                       "date:\n\n" + "\n".join(lines) + "\n\nPlease upload the files, or mark a request Not available "
                       f"with a short comment:\n{mailer.app_link(f'/e/{eng.id}/documents')}\n\nThank you.\n")
    for d in due:
        audit.log(db, "reminder", d, new_value={"to": sorted(rcpts), "sent": sent})
    return {"engagement": eng.code, "overdue": len(docs), "reminded": len(due), "recipients": sorted(rcpts),
            "sent": sent}


def run_all(db: Session) -> list[dict]:
    """Nightly: every engagement that is not Locked."""
    out = []
    for eng in db.execute(select(Engagement).where(Engagement.archived_at.is_(None),
                                                   Engagement.status != "Locked")).scalars():
        r = send_for_engagement(db, eng)
        if r["reminded"]:
            log.info("Reminders sent", extra={"engagement": eng.code, "count": r["reminded"]})
        out.append(r)
    db.commit()
    return out
