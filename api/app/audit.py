"""Audit and traceability core (Epic 2).

- Every ORM write produces audit_event rows automatically, one per changed field
  (US-2.2), via a SQLAlchemy before_flush hook.
- Key judgement fields require a reason (US-2.4): the request must carry one.
- Approved steps and Locked engagements are read-only (US-4.4, US-13.5).
- Events are hash-chained: hash = SHA-256(content + prev_hash) (US-2.3).
- The table itself is append-only through a database trigger (US-2.1).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import event, inspect, select, text
from sqlalchemy.orm import Session, attributes

from .models import AuditEvent, Engagement, EngagementStep, utcnow

SKIP_FIELDS = {"updated_at", "updated_by", "row_version", "created_at", "created_by", "last_input_change_at",
               "password_hash", "totp_secret", "failed_logins", "locked_until"}
SECRET_FIELDS = {"password_hash", "totp_secret"}
INPUT_TYPES = {"topic_assessments", "scoring_rows", "candidates", "engagement_peers"}


class ReasonRequired(Exception):
    def __init__(self, fields: list[str]):
        self.fields = fields
        super().__init__(f"A reason is required to change: {', '.join(fields)}")


class StepLocked(Exception):
    def __init__(self, step_no: int):
        self.step_no = step_no
        super().__init__(f"Step {step_no} is approved and read-only. Reopen it (with a reason) to edit.")


class EngagementLocked(Exception):
    def __init__(self):
        super().__init__("The engagement is Locked. An Admin must unlock it (with a reason) before any change.")


WORKSHOP_TAG = "[workshop]"


@dataclass
class AuditContext:
    user_id: uuid.UUID | None = None
    user_email: str | None = None
    role: str | None = None
    ip: str | None = None
    request_id: str | None = None
    reason: str | None = None
    allow_locked: bool = False
    allow_approved_steps: bool = False
    extra: dict = field(default_factory=dict)


def set_context(session: Session, ctx: AuditContext) -> None:
    session.info["audit_ctx"] = ctx


def get_context(session: Session) -> AuditContext:
    return session.info.get("audit_ctx") or AuditContext()


def jsonable(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (uuid.UUID,)):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes):
        return f"<{len(v)} bytes>"
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [jsonable(x) for x in v]
    return str(v)


def event_content(ev: AuditEvent) -> str:
    payload = {
        "seq": ev.seq,
        "ts": jsonable(ev.ts.astimezone(timezone.utc) if ev.ts.tzinfo else ev.ts.replace(tzinfo=timezone.utc)),
        "tenant_id": jsonable(ev.tenant_id),
        "engagement_id": jsonable(ev.engagement_id),
        "user_id": jsonable(ev.user_id),
        "action": ev.action,
        "object_type": ev.object_type,
        "object_id": ev.object_id,
        "field": ev.field,
        "old_value": ev.old_value,
        "new_value": ev.new_value,
        "reason": ev.reason,
        "request_id": ev.request_id,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_hash(ev: AuditEvent, prev_hash: str | None) -> str:
    return hashlib.sha256((event_content(ev) + (prev_hash or "")).encode("utf-8")).hexdigest()


def _code(obj) -> str | None:
    attr = getattr(obj, "__code_attr__", "code")
    v = getattr(obj, attr, None)
    return None if v is None else str(v)


def _scope(obj) -> tuple:
    return getattr(obj, "tenant_id", None), getattr(obj, "engagement_id", None)


def new_event(ctx: AuditContext, action: str, obj=None, **kw) -> AuditEvent:
    tenant_id, engagement_id = _scope(obj) if obj is not None else (None, None)
    ev = AuditEvent(
        id=uuid.uuid4(),
        ts=utcnow(),
        tenant_id=kw.pop("tenant_id", tenant_id),
        engagement_id=kw.pop("engagement_id", engagement_id),
        user_id=ctx.user_id,
        user_email=ctx.user_email,
        role=ctx.role,
        ip=ctx.ip,
        request_id=ctx.request_id,
        action=action,
        object_type=obj.__tablename__ if obj is not None else kw.pop("object_type", None),
        object_id=str(obj.id) if obj is not None else kw.pop("object_id", None),
        object_code=_code(obj) if obj is not None else kw.pop("object_code", None),
        reason=kw.pop("reason", ctx.reason),
        **kw,
    )
    return ev


def log(session: Session, action: str, obj=None, **kw) -> AuditEvent:
    """Record a non-ORM action (login, download, export, run, view_sensitive...)."""
    ev = new_event(get_context(session), action, obj, **kw)
    session.add(ev)
    return ev


def _step_for(obj, field_name: str | None):
    st = getattr(obj, "__step__", None)
    if st is None:
        return None
    if isinstance(st, int):
        return st
    if field_name is None:
        return None
    return st.get(field_name)


@event.listens_for(Session, "before_flush")
def _before_flush(session: Session, flush_context, instances):  # noqa: C901
    ctx = get_context(session)
    approved_cache: dict = {}
    engagement_cache: dict = {}

    def engagement_of(obj):
        eid = getattr(obj, "engagement_id", None)
        if eid is None:
            return None
        if isinstance(obj, Engagement):
            return obj
        if eid not in engagement_cache:
            engagement_cache[eid] = session.get(Engagement, eid)
        return engagement_cache[eid]

    def approved_steps(eid) -> set[int]:
        if eid not in approved_cache:
            rows = session.execute(
                select(EngagementStep.step_no).where(
                    EngagementStep.engagement_id == eid, EngagementStep.status == "Approved"
                )
            ).scalars()
            approved_cache[eid] = set(rows)
        return approved_cache[eid]

    def guard(obj, field_names: list[str | None], is_new: bool):
        eng = engagement_of(obj)
        if eng is None or isinstance(obj, EngagementStep):
            return
        if eng.status == "Locked" and not ctx.allow_locked and not (isinstance(obj, Engagement) and field_names == ["status"]):
            raise EngagementLocked()
        if ctx.allow_approved_steps:
            return
        approved = approved_steps(eng.id)
        for f in field_names:
            step = _step_for(obj, f)
            if step is not None and step in approved:
                raise StepLocked(step)

    events: list[AuditEvent] = []
    touched_engagements = set()

    for obj in list(session.new):
        if isinstance(obj, AuditEvent) or not getattr(obj, "__audit__", False):
            continue
        if getattr(obj, "id", "missing") is None:
            obj.id = uuid.uuid4()  # assign now so the create event records the real id
        if hasattr(obj, "created_by") and obj.created_by is None:
            obj.created_by = ctx.user_id
            obj.updated_by = ctx.user_id
        guard(obj, [None] if isinstance(getattr(obj, "__step__", None), int) else [], True)
        mapper = inspect(obj).mapper
        values = {
            c.key: jsonable(getattr(obj, c.key))
            for c in mapper.column_attrs
            if c.key not in SKIP_FIELDS and c.key not in SECRET_FIELDS
        }
        events.append(new_event(ctx, "create", obj, new_value=values))
        if obj.__tablename__ in INPUT_TYPES:
            touched_engagements.add(getattr(obj, "engagement_id", None))

    for obj in list(session.dirty):
        if isinstance(obj, AuditEvent) or not getattr(obj, "__audit__", False):
            continue
        if not session.is_modified(obj, include_collections=False):
            continue
        state = inspect(obj)
        changes = []
        for attr in state.mapper.column_attrs:
            key = attr.key
            if key in SKIP_FIELDS:
                continue
            hist = attributes.get_history(obj, key)
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            if jsonable(old) == jsonable(new):
                continue
            changes.append((key, old, new))
        if not changes:
            continue
        guard(obj, [c[0] for c in changes], False)
        need = [
            k for k, old, new in changes
            if k in obj.__reason_fields__ and old not in (None, "", []) and not (ctx.reason or "").strip()
        ]
        if need:
            raise ReasonRequired(need)
        if hasattr(obj, "updated_by"):
            obj.updated_by = ctx.user_id
        for key, old, new in changes:
            if key == "archived_at":
                action = "archive" if new is not None else "restore"
            elif key == "status":
                action = "status_change"
            else:
                action = "update"
            if key in SECRET_FIELDS:
                old, new = "***", "***"
            events.append(new_event(ctx, action, obj, field=key, old_value=jsonable(old), new_value=jsonable(new)))
        if obj.__tablename__ in INPUT_TYPES or (
            isinstance(obj, Engagement) and any(c[0] in ("profile", "horizons") for c in changes)
        ):
            touched_engagements.add(getattr(obj, "engagement_id", None))

    for eid in touched_engagements:
        eng = session.get(Engagement, eid) if eid else None
        if eng is not None:
            eng.last_input_change_at = datetime.now(timezone.utc)

    for ev in events:
        session.add(ev)

    pending = [o for o in session.new if isinstance(o, AuditEvent) and o.seq is None]
    if not pending:
        return
    # Changes made while the validation workshop is open are tagged as one set (US-13.3).
    for ev in pending:
        if ev.engagement_id is None or ev.action in ("workshop_start", "workshop_end"):
            continue
        if ev.engagement_id not in engagement_cache:
            engagement_cache[ev.engagement_id] = session.get(Engagement, ev.engagement_id)
        eng = engagement_cache[ev.engagement_id]
        if eng is not None and eng.workshop_mode and not (ev.reason or "").startswith(WORKSHOP_TAG):
            ev.reason = f"{WORKSHOP_TAG} {ev.reason or ''}".strip()
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(724391)"))
    last = session.execute(
        select(AuditEvent.seq, AuditEvent.hash).order_by(AuditEvent.seq.desc()).limit(1)
    ).first()
    seq, prev = (last[0], last[1]) if last else (0, None)
    for ev in pending:
        seq += 1
        ev.seq = seq
        ev.prev_hash = prev
        ev.hash = compute_hash(ev, prev)
        prev = ev.hash


def verify_chain(session: Session) -> dict:
    """Recompute the hash chain (US-2.3). Returns the first break, if any."""
    prev = None
    count = 0
    for ev in session.execute(select(AuditEvent).order_by(AuditEvent.seq)).scalars().yield_per(1000):
        count += 1
        if ev.prev_hash != prev or compute_hash(ev, prev) != ev.hash:
            return {"ok": False, "events_checked": count, "broken_at_seq": ev.seq, "event_id": str(ev.id)}
        prev = ev.hash
    return {"ok": True, "events_checked": count}
