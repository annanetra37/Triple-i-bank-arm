"""Engine runs, lineage, release, quality checks, exports (Epics 2, 11, 13, 15, 16)."""

from __future__ import annotations

import io
import uuid

from emt_engine import run_engine, snapshot_hash
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, jobs, storage
from ..deps import current_user, engagement_for, get_db, require
from ..models import (
    SCORE_FIELDS,
    AcceptedWarning,
    AuditEvent,
    Citation,
    Export,
    LibraryVersion,
    Run,
    User,
    utcnow,
)
from ..security import bank_tenants, role_names
from ..snapshot import all_checks, blocking, build_snapshot
from ..util import to_dict
from .documents import citation_payload

router = APIRouter(tags=["runs"])


def _bank_view(user: User, eng) -> bool:
    return eng.tenant_id in bank_tenants(user) and not (role_names(user) & {"consultant", "lead_reviewer", "admin", "auditor"})


def _run_summary(r: Run) -> dict:
    res = r.results or {}
    return {
        "id": str(r.id), "run_no": r.run_no, "status": r.status, "created_at": r.created_at.isoformat(),
        "created_by": str(r.created_by) if r.created_by else None, "library_version_code": r.library_version_code,
        "engine_version": r.engine_version, "input_hash": r.input_hash, "result_hash": r.result_hash,
        "ratings": res.get("ratings"), "funnel": res.get("funnel"),
        "errors": sum(1 for c in (r.checks or []) if c["severity"] == "error"),
        "warnings": sum(1 for c in (r.checks or []) if c["severity"] == "warning"),
        "released_at": r.released_at.isoformat() if r.released_at else None, "error": r.error,
    }


@router.post("/engagements/{eid}/runs")
def start_run(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "run_engine")
    lib = db.get(LibraryVersion, eng.library_version_id)
    snap = build_snapshot(db, eng)
    n = db.execute(select(func.count()).select_from(Run).where(Run.engagement_id == eid)).scalar() + 1
    run = Run(tenant_id=eng.tenant_id, engagement_id=eid, run_no=n, status="queued", library_version_code=lib.code,
              input_snapshot=snap, input_hash=snapshot_hash(snap))
    db.add(run)
    db.flush()
    audit.log(db, "run", run, new_value={"run_no": n, "input_hash": run.input_hash})
    db.commit()
    jobs.dispatch(jobs.execute_run, str(run.id), jobs.ctx_dict(audit.get_context(db)))
    db.refresh(run)
    return _run_summary(run)


@router.get("/engagements/{eid}/runs")
def list_runs(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    q = select(Run).where(Run.engagement_id == eid).order_by(Run.run_no.desc())
    if _bank_view(user, eng):
        q = q.where(Run.released_at.is_not(None))
    return [_run_summary(r) for r in db.execute(q).scalars()]


def _get_run(db: Session, user: User, run_id: uuid.UUID) -> Run:
    r = db.get(Run, run_id)
    if r is None:
        raise HTTPException(404, "Run not found")
    eng = engagement_for(db, user, r.engagement_id)
    if _bank_view(user, eng) and r.released_at is None:
        raise HTTPException(404, "Run not found")
    return r


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _get_run(db, user, run_id)
    return _run_summary(r) | {"results": r.results, "checks": r.checks}


@router.get("/runs/{run_id}/snapshot")
def get_snapshot(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _get_run(db, user, run_id)
    require(db, user, "view_audit")
    return {"input_snapshot": r.input_snapshot, "input_hash": r.input_hash}


@router.post("/runs/{run_id}/reproduce")
def reproduce(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Re-run the frozen snapshot and compare result hashes (US-2.7)."""
    r = _get_run(db, user, run_id)
    again = run_engine(r.input_snapshot)
    h = snapshot_hash(again)
    audit.log(db, "reproduce", r, new_value={"result_hash": h, "matches": h == r.result_hash})
    return {"original_result_hash": r.result_hash, "reproduced_result_hash": h, "identical": h == r.result_hash,
            "input_hash_ok": snapshot_hash(r.input_snapshot) == r.input_hash}


@router.post("/runs/{run_id}/release")
def release(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _get_run(db, user, run_id)
    require(db, user, "approve_steps", r.tenant_id)
    if r.status != "done":
        raise HTTPException(409, "Only completed runs can be released")
    r.released_at, r.released_by = utcnow(), user.id
    audit.log(db, "release", r, new_value={"run_id": str(r.id)})
    return _run_summary(r)


def _last_change(db: Session, object_id: str, field: str, before) -> dict | None:
    ev = db.execute(select(AuditEvent).where(AuditEvent.object_id == object_id, AuditEvent.ts <= before,
                    ((AuditEvent.field == field) | (AuditEvent.action == "create")))
                    .order_by(AuditEvent.seq.desc()).limit(1)).scalar_one_or_none()
    if ev is None:
        return None
    return {"by": ev.user_email, "at": ev.ts.isoformat(), "reason": ev.reason, "action": ev.action,
            "old_value": ev.old_value, "new_value": ev.new_value if ev.field else None}


@router.get("/runs/{run_id}/lineage/row/{row_id}")
def lineage_row(run_id: uuid.UUID, row_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What built this score: result, L and M, every factor with who/when/why, citations (US-2.8)."""
    r = _get_run(db, user, run_id)
    res = next((x for x in (r.results or {}).get("rows", []) if x["row_id"] == row_id), None)
    inp = next((x for x in r.input_snapshot.get("rows", []) if x["id"] == row_id), None)
    if res is None or inp is None:
        raise HTTPException(404, "Row not in this run")
    factors = []
    for f in SCORE_FIELDS + ["chosen_horizon", "event_basis"]:
        factors.append({"field": f, "value": inp.get(f), "last_change": _last_change(db, row_id, f, r.created_at)})
    cites = []
    for c in db.execute(select(Citation).where(Citation.object_id == uuid.UUID(row_id),
                        Citation.created_at <= r.created_at)).scalars():
        p = citation_payload(db, c)
        cites.append({"field": c.field, "kind": p["kind"], "document": f"{p['document_code']} {p['document_title']}",
                      "version": p["version_no"], "sha256": p["sha256"], "page": c.page, "quote": c.quote,
                      "value": p.get("value"), "archived": c.archived_at is not None})
    params = r.input_snapshot["parameters"]
    side = "opportunity" if inp.get("side") == "opportunity" else "risk"
    return {"run": _run_summary(r), "result": res, "inputs": inp, "factors": factors, "citations": cites,
            "weights": {"likelihood": params["likelihood_weights"][side], "magnitude": params["magnitude_weights"]},
            "thresholds": params["thresholds"]}


@router.get("/runs/{run_id}/lineage/rating/{rating}")
def lineage_count(run_id: uuid.UUID, rating: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _get_run(db, user, run_id)
    rows = [x for x in (r.results or {}).get("rows", []) if x["rating"] == rating]
    return {"count": len(rows), "rows": [{"row_id": x["row_id"], "code": x["code"], "score": x["score"]} for x in rows]}


ROW_INPUTS = SCORE_FIELDS + ["chosen_horizon", "event_basis", "provisional"]
TOPIC_INPUTS = ["l1_result", "s1", "s2", "s3", "s4", "s5", "critical_rule_applied", "verdict", "merge_target_code",
                "l3_override_role", "is_lead"]


def _reasons(db: Session, object_id: str, field: str, after, before) -> list[dict]:
    evs = db.execute(select(AuditEvent).where(AuditEvent.object_id == object_id, AuditEvent.field == field,
                     AuditEvent.ts > after, AuditEvent.ts <= before).order_by(AuditEvent.seq)).scalars()
    return [{"by": e.user_email, "at": e.ts.isoformat(), "reason": e.reason, "old": e.old_value, "new": e.new_value}
            for e in evs]


@router.get("/runs/{a_id}/compare/{b_id}")
def compare_runs(a_id: uuid.UUID, b_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Two runs side by side: what changed in results and inputs, with the reasons from the log (US-2.9)."""
    a, b = _get_run(db, user, a_id), _get_run(db, user, b_id)
    if a.engagement_id != b.engagement_id:
        raise HTTPException(422, "Compare two runs of the same engagement")
    if a.created_at > b.created_at:
        a, b = b, a
    ra = {r["code"]: r for r in (a.results or {}).get("rows", [])}
    rb = {r["code"]: r for r in (b.results or {}).get("rows", [])}
    ia = {r["id"]: r for r in a.input_snapshot.get("rows", [])}
    ib = {r["id"]: r for r in b.input_snapshot.get("rows", [])}
    rows = []
    for code in sorted(set(ra) | set(rb)):
        x, y = ra.get(code), rb.get(code)
        rid = (y or x)["row_id"]
        inputs = []
        for f in ROW_INPUTS:
            va, vb = (ia.get(rid) or {}).get(f), (ib.get(rid) or {}).get(f)
            if va != vb:
                inputs.append({"field": f, "before": va, "after": vb,
                               "changes": _reasons(db, rid, f, a.created_at, b.created_at)})
        status = "added" if x is None else "removed" if y is None else (
            "changed" if (x["score"], x["rating"]) != (y["score"], y["rating"]) or inputs else "same")
        rows.append({"code": code, "name": (y or x).get("name"), "status": status,
                     "before": {"score": x["score"], "rating": x["rating"]} if x else None,
                     "after": {"score": y["score"], "rating": y["rating"]} if y else None, "inputs": inputs})
    ta = {t["assessment_id"]: t for t in a.input_snapshot.get("topics", [])}
    tb = {t["assessment_id"]: t for t in b.input_snapshot.get("topics", [])}
    fa = {t["topic_id"]: t.get("final_role") for t in (a.results or {}).get("topics", [])}
    fb = {t["topic_id"]: t.get("final_role") for t in (b.results or {}).get("topics", [])}
    topics = []
    for aid in sorted(set(ta) | set(tb), key=lambda k: (tb.get(k) or ta.get(k))["code"]):
        x, y = ta.get(aid) or {}, tb.get(aid) or {}
        ch = [{"field": f, "before": x.get(f), "after": y.get(f),
               "changes": _reasons(db, aid, f, a.created_at, b.created_at)}
              for f in TOPIC_INPUTS if x.get(f) != y.get(f)]
        tid = (y or x)["topic_id"]
        if ch or fa.get(tid) != fb.get(tid):
            topics.append({"code": (y or x)["code"], "name": (y or x).get("name"), "role_before": fa.get(tid),
                           "role_after": fb.get(tid), "inputs": ch})
    pa, pb = a.input_snapshot.get("parameters", {}), b.input_snapshot.get("parameters", {})
    return {
        "a": _run_summary(a), "b": _run_summary(b),
        "ratings": {"before": (a.results or {}).get("ratings"), "after": (b.results or {}).get("ratings")},
        "funnel": {"before": (a.results or {}).get("funnel"), "after": (b.results or {}).get("funnel")},
        "library_changed": a.library_version_code != b.library_version_code,
        "parameters_changed": sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k)),
        "rows": rows, "topics": topics,
    }


# --------------------------------------------------------------------------- checks


@router.get("/engagements/{eid}/checks")
def checks(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    issues = all_checks(db, eng)
    audit.log(db, "checks", eng, new_value={"errors": len(blocking(issues)),
                                            "warnings": sum(1 for i in issues if i["severity"] == "warning")})
    return issues


class AcceptIn(BaseModel):
    code: str
    object_id: str | None = None
    reason: str


@router.post("/engagements/{eid}/accepted-warnings")
def accept_warning(eid: uuid.UUID, body: AcceptIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    require(db, user, "approve_steps", eng.tenant_id)
    if not body.reason.strip():
        raise HTTPException(422, "A reason is required")
    db.add(AcceptedWarning(tenant_id=eng.tenant_id, engagement_id=eid, code=body.code, object_id=body.object_id,
                           reason=body.reason))
    return {"ok": True}


# --------------------------------------------------------------------------- exports


class ExportIn(BaseModel):
    run_id: uuid.UUID
    recipient: str | None = None
    kind: str = "client_workbook"


@router.post("/engagements/{eid}/exports")
def create_export(eid: uuid.UUID, body: ExportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "export")
    run = _get_run(db, user, body.run_id)
    if run.engagement_id != eid or run.status != "done":
        raise HTTPException(422, "Pick a completed run of this engagement")
    issues = all_checks(db, eng)
    errs = blocking(issues)
    if errs:
        raise HTTPException(422, {"message": f"Export blocked: {len(errs)} quality-check errors", "errors": errs})
    if body.kind not in jobs.EXPORT_KINDS:
        raise HTTPException(422, "Kind must be client_workbook, word_report or slide_pack")
    exp = jobs.create_export(db, eng, run, body.recipient, issues, user.email, body.kind)
    db.flush()
    audit.log(db, "export", exp, new_value={"kind": exp.kind, "version_no": exp.version_no, "sha256": exp.sha256, "run_id": str(run.id),
                                            "recipient": body.recipient})
    return to_dict(exp)


@router.get("/engagements/{eid}/exports")
def list_exports(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    rows = db.execute(select(Export).where(Export.engagement_id == eid).order_by(Export.version_no.desc())).scalars()
    return [to_dict(e, {"checks_result"}) for e in rows]


@router.get("/exports/{xid}/download")
def download_export(xid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    e = db.get(Export, xid)
    if e is None:
        raise HTTPException(404, "Not found")
    engagement_for(db, user, e.engagement_id, "export")
    audit.log(db, "download", e)
    data = storage.get(db, e.storage_key)
    return StreamingResponse(io.BytesIO(data),
                             media_type=jobs.EXPORT_KINDS.get(e.kind, jobs.EXPORT_KINDS["client_workbook"])[2],
                             headers={"Content-Disposition": f'attachment; filename="{e.filename}"'})
