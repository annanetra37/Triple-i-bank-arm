"""Engagements, bank profile, horizons, step workflow, members, dashboard (Epic 4)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, engagement_for, get_db, require
from ..models import (
    ENGAGEMENT_STATUSES,
    STEPS,
    Document,
    Engagement,
    EngagementMember,
    EngagementStep,
    LibraryVersion,
    RequestTemplate,
    Run,
    Tenant,
    Topic,
    TopicAssessment,
    User,
    utcnow,
)
from ..security import bank_tenants, role_names
from ..snapshot import OPEN_REQUEST_STATUSES
from ..util import check_version, to_dict

router = APIRouter(prefix="/engagements", tags=["engagements"])

DEFAULT_HORIZONS = {
    "short_years": 1, "medium_years": 5,
    "short_link": "Annual budget cycle", "medium_link": "Strategy period", "long_link": "Beyond the strategy period",
}


class EngagementIn(BaseModel):
    tenant_id: uuid.UUID
    name: str
    financial_year: int
    library_version_id: uuid.UUID
    member_ids: list[uuid.UUID] = []


@router.get("")
def list_engagements(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import can_see_engagement

    rows = db.execute(select(Engagement).where(Engagement.archived_at.is_(None))
                      .order_by(Engagement.created_at.desc())).scalars().all()
    tenants = {t.id: t for t in db.execute(select(Tenant)).scalars()}
    out = []
    for e in rows:
        if can_see_engagement(db, user, e):
            out.append(to_dict(e) | {"tenant_name": tenants[e.tenant_id].name, "tenant_code": tenants[e.tenant_id].code})
    return out


@router.post("")
def create_engagement(body: EngagementIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "create_engagement")
    tenant = db.get(Tenant, body.tenant_id)
    lib = db.get(LibraryVersion, body.library_version_id)
    if tenant is None or lib is None:
        raise HTTPException(404, "Bank or library version not found")
    if lib.status != "Published":
        raise HTTPException(422, "Engagements must be pinned to a Published library version")
    n = db.execute(select(func.count()).select_from(Engagement).where(Engagement.tenant_id == tenant.id)).scalar() + 1
    eng = Engagement(tenant_id=tenant.id, code=f"{tenant.code}-{body.financial_year}-{n:02d}", name=body.name,
                     financial_year=body.financial_year, library_version_id=lib.id, status="Setup",
                     profile={}, horizons=dict(DEFAULT_HORIZONS))
    db.add(eng)
    db.flush()
    for no, name in STEPS:
        db.add(EngagementStep(tenant_id=tenant.id, engagement_id=eng.id, step_no=no, name=name))
    for uid in {user.id, *body.member_ids}:
        db.add(EngagementMember(tenant_id=tenant.id, engagement_id=eng.id, user_id=uid))
    for t in db.execute(select(Topic).where(Topic.library_version_id == lib.id, Topic.archived_at.is_(None))).scalars():
        db.add(TopicAssessment(tenant_id=tenant.id, engagement_id=eng.id, topic_id=t.id, code=t.code,
                               l1_result=t.preset_role))
    for i, r in enumerate(db.execute(select(RequestTemplate).where(RequestTemplate.library_version_id == lib.id)
                                     .order_by(RequestTemplate.code)).scalars(), start=1):
        db.add(Document(tenant_id=tenant.id, engagement_id=eng.id, code=f"D{i:02d}", title=r.title, purpose=r.purpose,
                        priority=r.priority, request_code=r.code, status="Not requested"))
    db.flush()
    return to_dict(eng)


@router.get("/{eid}")
def get_engagement(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    tenant = db.get(Tenant, eng.tenant_id)
    lib = db.get(LibraryVersion, eng.library_version_id)
    steps = db.execute(select(EngagementStep).where(EngagementStep.engagement_id == eid)
                       .order_by(EngagementStep.step_no)).scalars().all()
    members = db.execute(select(User).join(EngagementMember, EngagementMember.user_id == User.id).where(
        EngagementMember.engagement_id == eid, EngagementMember.archived_at.is_(None))).scalars().all()
    pbt = (eng.profile or {}).get("pbt")
    anchors = None
    if pbt:
        pct = lib.parameters.get("financial_anchor_pct_pbt", {})
        anchors = {k: int(round(float(pbt) * v / 100)) for k, v in pct.items()}
    return {
        "engagement": to_dict(eng),
        "tenant": to_dict(tenant, {"loan_mapping"}),
        "library_version": {"id": str(lib.id), "code": lib.code, "status": lib.status},
        "steps": [to_dict(s) for s in steps],
        "members": [{"id": str(m.id), "name": m.name, "email": m.email} for m in members],
        "financial_anchors_amd": anchors,
        "my_roles": sorted(role_names(user)),
        "is_bank_user": eng.tenant_id in bank_tenants(user),
    }


@router.get("/{eid}/dashboard")
def dashboard(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..snapshot import all_checks

    eng = engagement_for(db, user, eid)
    docs = db.execute(select(Document.status, func.count()).where(Document.engagement_id == eid,
                      Document.archived_at.is_(None)).group_by(Document.status)).all()
    last = db.execute(select(Run).where(Run.engagement_id == eid).order_by(Run.run_no.desc()).limit(1)).scalar_one_or_none()
    issues = all_checks(db, eng)
    steps = db.execute(select(EngagementStep).where(EngagementStep.engagement_id == eid)
                       .order_by(EngagementStep.step_no)).scalars().all()
    return {
        "steps": [{"step_no": s.step_no, "name": s.name, "status": s.status} for s in steps],
        "documents_by_status": {k: v for k, v in docs},
        "open_requests": sum(v for k, v in docs if k in OPEN_REQUEST_STATUSES),
        "check_errors": sum(1 for i in issues if i["severity"] == "error"),
        "check_warnings": sum(1 for i in issues if i["severity"] == "warning" and not i.get("accepted")),
        "last_run": None if last is None else {
            "id": str(last.id), "run_no": last.run_no, "status": last.status,
            "created_at": last.created_at.isoformat(),
            "ratings": (last.results or {}).get("ratings"), "funnel": (last.results or {}).get("funnel"),
            "stale": bool(eng.last_input_change_at and last.created_at < eng.last_input_change_at),
        },
    }


class EngagementPatch(BaseModel):
    name: str | None = None
    profile: dict | None = None
    horizons: dict | None = None
    row_version: int | None = None


PROFILE_KEYS = {"pbt", "equity", "total_gross_loans", "perimeter", "associates", "segments", "client_numbers",
                "reporting_currency", "citations"}


@router.patch("/{eid}")
def patch_engagement(eid: uuid.UUID, body: EngagementPatch, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    check_version(eng, body.row_version)
    warning = None
    if body.name is not None:
        eng.name = body.name
    if body.profile is not None:
        eng.profile = {k: v for k, v in body.profile.items() if k in PROFILE_KEYS}
    if body.horizons is not None and body.horizons != eng.horizons:
        started = db.execute(select(func.count()).select_from(Run).where(Run.engagement_id == eid)).scalar()
        if started and not (audit.get_context(db).reason or "").strip():
            raise HTTPException(422, {"reason_required": ["horizons"],
                                      "message": "Scoring has started: a reason is required to change horizons."})
        eng.horizons = body.horizons
        if started:
            warning = "Horizons changed after scoring started: review the scores and re-run the engine."
    db.flush()
    return to_dict(eng) | {"warning": warning}


class StatusIn(BaseModel):
    status: str


@router.post("/{eid}/status")
def set_status(eid: uuid.UUID, body: StatusIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    if body.status not in ENGAGEMENT_STATUSES:
        raise HTTPException(422, "Unknown status")
    roles = role_names(user)
    ctx = audit.get_context(db)
    if eng.status == "Locked":
        if "admin" not in roles:
            raise HTTPException(403, "Only an Admin can unlock (with a reason)")
        if not (ctx.reason or "").strip():
            raise HTTPException(422, {"reason_required": ["status"], "message": "Unlocking needs a reason"})
        ctx.allow_locked = True
    elif "lead_reviewer" not in roles and "admin" not in roles:
        raise HTTPException(403, "Only a lead reviewer changes the engagement status")
    if ENGAGEMENT_STATUSES.index(body.status) < ENGAGEMENT_STATUSES.index(eng.status) and not (ctx.reason or "").strip():
        raise HTTPException(422, {"reason_required": ["status"], "message": "Moving status backwards needs a reason"})
    if body.status == "Validated" and eng.status != "Validated":
        from emt_engine import run_engine

        from ..snapshot import build_snapshot, workflow_checks

        q15 = [i for i in workflow_checks(db, eng, run_engine(build_snapshot(db, eng))) if i["code"] == "Q15"]
        if q15:
            raise HTTPException(422, f"{len(q15)} Medium rows still need a workshop decision (Q15): "
                                     + ", ".join(i["object_code"] for i in q15[:8]))
    eng.status = body.status
    db.flush()
    return to_dict(eng)


class StepIn(BaseModel):
    to: str  # Draft / In review / Approved


@router.post("/{eid}/steps/{step_no}")
def transition_step(eid: uuid.UUID, step_no: int, body: StepIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    step = db.execute(select(EngagementStep).where(EngagementStep.engagement_id == eid,
                                                   EngagementStep.step_no == step_no)).scalar_one_or_none()
    if step is None:
        raise HTTPException(404, "Step not found")
    roles = role_names(user)
    ctx = audit.get_context(db)
    order = ["Draft", "In review", "Approved"]
    if body.to not in order:
        raise HTTPException(422, "Unknown step status")
    if body.to == "Approved":
        require(db, user, "approve_steps", eng.tenant_id)
        if step_no == 2:
            from ..snapshot import api_checks

            q09 = [i for i in api_checks(db, eng) if i["code"] == "Q09"]
            if q09:
                raise HTTPException(422, "Reconciliation differences need an explanation before approval (Q09)")
    elif not roles & {"lead_reviewer", "consultant"}:
        raise HTTPException(403, "Not allowed")
    if order.index(body.to) < order.index(step.status):
        if not (ctx.reason or "").strip():
            raise HTTPException(422, {"reason_required": ["status"], "message": "Reopening a step needs a reason"})
        if step.status == "Approved":
            audit.log(db, "reopen", step, reason=ctx.reason)
            # Notification to the reviewer: recorded as an audit event; email delivery needs a mail provider.
    step.status = body.to
    if body.to == "Approved":
        step.approved_by, step.approved_at = user.id, utcnow()
        audit.log(db, "approve", step)
        if eng.status == "Setup":
            eng.status = "In progress"
    elif step.approved_at:
        step.approved_by, step.approved_at = None, None
    if body.to != "Draft" and eng.status == "Setup":
        eng.status = "In progress"
    db.flush()
    return to_dict(step)


class MemberIn(BaseModel):
    user_id: uuid.UUID


@router.post("/{eid}/members")
def add_member(eid: uuid.UUID, body: MemberIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    require(db, user, "create_engagement")
    exists = db.execute(select(EngagementMember).where(EngagementMember.engagement_id == eid,
                        EngagementMember.user_id == body.user_id, EngagementMember.archived_at.is_(None))).first()
    if not exists:
        db.add(EngagementMember(tenant_id=eng.tenant_id, engagement_id=eid, user_id=body.user_id))
    return {"ok": True}


@router.delete("/{eid}/members/{uid}")
def remove_member(eid: uuid.UUID, uid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    require(db, user, "create_engagement")
    reason = (audit.get_context(db).reason or "").strip()
    if not reason:
        raise HTTPException(422, "A reason is required")
    for m in db.execute(select(EngagementMember).where(EngagementMember.engagement_id == eid,
                        EngagementMember.user_id == uid, EngagementMember.archived_at.is_(None))).scalars():
        m.archived_at, m.archived_by, m.archive_reason = utcnow(), user.id, reason
    return {"ok": True}
