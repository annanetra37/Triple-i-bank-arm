"""Build the frozen engine input snapshot from the database, and API-side checks."""

from __future__ import annotations

import io

from emt_engine import run_checks
from emt_engine.run import run_engine
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    SCORE_FIELDS,
    AcceptedWarning,
    AuditEvent,
    Candidate,
    Citation,
    Document,
    DocumentVersion,
    Engagement,
    EngagementPeer,
    EngagementStep,
    Export,
    LibraryVersion,
    LoanDataset,
    Peer,
    PeerScore,
    Run,
    ScoringRow,
    Topic,
    TopicAssessment,
)

OPEN_REQUEST_STATUSES = {"Requested", "Partially received"}


def _s(v):
    return None if v is None else str(v)


def build_snapshot(db: Session, eng: Engagement) -> dict:
    lib = db.get(LibraryVersion, eng.library_version_id)
    topics = {t.id: t for t in db.execute(select(Topic).where(Topic.library_version_id == lib.id)).scalars()}
    assessments = db.execute(
        select(TopicAssessment).where(TopicAssessment.engagement_id == eng.id, TopicAssessment.archived_at.is_(None))
    ).scalars().all()

    cite_counts: dict[tuple, int] = {}
    for obj_id, field, n in db.execute(
        select(Citation.object_id, Citation.field, func.count())
        .where(Citation.engagement_id == eng.id, Citation.archived_at.is_(None))
        .group_by(Citation.object_id, Citation.field)
    ):
        cite_counts[(obj_id, field)] = n

    snap_topics = []
    for a in sorted(assessments, key=lambda x: x.code):
        t = topics.get(a.topic_id)
        snap_topics.append({
            "topic_id": str(a.topic_id),
            "assessment_id": str(a.id),
            "code": a.code,
            "name": t.name if t else None,
            "preset_role": t.preset_role if t else None,
            "s2_relevant": bool(t.s2_relevant) if t else False,
            "l1_result": a.l1_result,
            "s1": a.s1, "s2": a.s2, "s3": a.s3, "s4": a.s4, "s5": a.s5,
            "critical_rule_applied": a.critical_rule_applied,
            "critical_signal": a.critical_signal,
            "critical_reason": a.critical_reason,
            "verdict": a.verdict,
            "merge_target_code": a.merge_target_code,
            "l3_override_role": a.l3_override_role,
            "candidate_id": _s(a.candidate_id),
            "is_lead": a.is_lead,
            "citation_count": {s: cite_counts.get((a.id, s), 0) for s in ("s1", "s2", "s3", "s4", "s5")},
        })

    selected = db.execute(
        select(EngagementPeer).where(EngagementPeer.engagement_id == eng.id, EngagementPeer.archived_at.is_(None))
    ).scalars().all()
    peer_ids = [p.peer_id for p in selected]
    peers = db.execute(select(Peer).where(Peer.id.in_(peer_ids))).scalars().all() if peer_ids else []
    peer_scores = db.execute(
        select(PeerScore).where(PeerScore.peer_id.in_(peer_ids), PeerScore.archived_at.is_(None))
    ).scalars().all() if peer_ids else []

    candidates = db.execute(
        select(Candidate).where(Candidate.engagement_id == eng.id, Candidate.archived_at.is_(None)).order_by(Candidate.code)
    ).scalars().all()
    rows = db.execute(
        select(ScoringRow).where(ScoringRow.engagement_id == eng.id, ScoringRow.archived_at.is_(None)).order_by(ScoringRow.code)
    ).scalars().all()
    docs = db.execute(
        select(Document.request_code, Document.status).where(Document.engagement_id == eng.id, Document.archived_at.is_(None))
    ).all()
    open_codes = {c for c, st in docs if c and st in OPEN_REQUEST_STATUSES}

    snap_rows = []
    for r in rows:
        d = {f: getattr(r, f) for f in SCORE_FIELDS}
        d.update({
            "id": str(r.id),
            "code": r.code,
            "candidate_id": str(r.candidate_id),
            "side": r.side,
            "source_topic_id": _s(r.source_topic_id),
            "event_basis": r.event_basis,
            "chosen_horizon": r.chosen_horizon,
            "event_description": r.event_description,
            "rationale": r.rationale,
            "provisional": r.provisional,
            "provisional_reason": r.provisional_reason,
            "funding_sources": r.funding_sources or [],
            "open_requests": sorted(set(r.linked_request_codes or []) & open_codes),
        })
        snap_rows.append(d)

    return {
        "engagement": {
            "id": str(eng.id), "code": eng.code, "name": eng.name, "financial_year": eng.financial_year,
            "horizons": eng.horizons, "profile": eng.profile,
        },
        "library_version": lib.code,
        "parameters": lib.parameters,
        "topics": snap_topics,
        "peers": [{"id": str(p.id), "name": p.name, "report_year": p.report_year} for p in peers],
        "peer_scores": [{"peer_id": str(s.peer_id), "topic_id": str(s.topic_id), "score": s.score} for s in peer_scores],
        "candidates": [{"id": str(c.id), "code": c.code, "name": c.name, "side": c.side, "rule_code": c.rule_code}
                       for c in candidates],
        "rows": snap_rows,
    }


def api_checks(db: Session, eng: Engagement) -> list[dict]:
    """Checks that need database state (Q09, Q10, Q11, Q17)."""
    issues = []
    latest = db.execute(
        select(Run).where(Run.engagement_id == eng.id, Run.status == "done").order_by(Run.run_no.desc()).limit(1)
    ).scalar_one_or_none()
    if latest and eng.last_input_change_at and latest.created_at < eng.last_input_change_at:
        issues.append({"code": "Q17", "severity": "warning",
                       "message": f"The latest run (#{latest.run_no}) is older than the latest input change. Run the engine again.",
                       "object_type": "run", "object_id": str(latest.id), "object_code": str(latest.run_no)})
    # Q11: citation pointing to an archived document
    rows = db.execute(
        select(Citation, Document)
        .join(DocumentVersion, DocumentVersion.id == Citation.document_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(Citation.engagement_id == eng.id, Citation.archived_at.is_(None), Document.archived_at.is_not(None))
    ).all()
    for c, d in rows:
        issues.append({"code": "Q11", "severity": "error",
                       "message": f"A citation points to archived document {d.code}",
                       "object_type": c.object_type, "object_id": str(c.object_id), "object_code": d.code})
    ds = db.execute(
        select(LoanDataset).where(LoanDataset.engagement_id == eng.id, LoanDataset.archived_at.is_(None))
        .order_by(LoanDataset.version_no.desc()).limit(1)
    ).scalar_one_or_none()
    if ds:
        share = (ds.tables or {}).get("unclassified_share", 0)
        if share > 0.05:
            issues.append({"code": "Q10", "severity": "warning",
                           "message": f"Unclassified NACE share is {share:.1%} (above 5%)",
                           "object_type": "loan_dataset", "object_id": str(ds.id), "object_code": f"v{ds.version_no}"})
        rec = (ds.tables or {}).get("reconciliation")
        if rec and not rec.get("within_tolerance") and not (ds.reconciliation_note or "").strip():
            issues.append({"code": "Q09", "severity": "warning",
                           "message": f"Loan book differs from the financial statements by {rec['difference_pct']:.1%} with no explanation",
                           "object_type": "loan_dataset", "object_id": str(ds.id), "object_code": f"v{ds.version_no}"})
    return issues


def workflow_checks(db: Session, eng: Engagement, results: dict) -> list[dict]:
    """Q08 (outputs match their run), Q14 (links to topics/requests that exist), Q15 (Medium rows decided),
    Q16 (a step reopened after approval and not approved again)."""
    issues: list[dict] = []
    # Q15: every Medium row needs a workshop decision once the engagement is Validated (US-13.2).
    rows = {str(r.id): r for r in db.execute(select(ScoringRow).where(
        ScoringRow.engagement_id == eng.id, ScoringRow.archived_at.is_(None))).scalars()}
    undecided = [r for r in results.get("rows", []) if r.get("rating") == "Medium"
                 and r["row_id"] in rows and not rows[r["row_id"]].decision]
    sev = "error" if eng.status in ("Validated", "Locked") else "warning"
    for r in undecided:
        issues.append({"code": "Q15", "severity": sev,
                       "message": f"Medium row {r['code']} has no workshop decision"
                       + ("" if sev == "error" else " (needed before the engagement can be Validated)"),
                       "object_type": "scoring_row", "object_id": r["row_id"], "object_code": r["code"]})
    # Q14: links that point to topics or requests that are not in this engagement.
    topic_codes = {c.upper() for c in db.execute(select(TopicAssessment.code).where(
        TopicAssessment.engagement_id == eng.id, TopicAssessment.archived_at.is_(None))).scalars()}
    cand_codes = {c.upper() for c in db.execute(select(Candidate.code).where(
        Candidate.engagement_id == eng.id, Candidate.archived_at.is_(None))).scalars()}
    docs = db.execute(select(Document).where(Document.engagement_id == eng.id, Document.archived_at.is_(None))).scalars().all()
    doc_codes = {d.code.upper() for d in docs} | {(d.request_code or "").upper() for d in docs if d.request_code}
    for d in docs:
        bad = [c for c in (d.linked_topic_codes or []) if str(c).upper() not in topic_codes | cand_codes]
        if bad:
            issues.append({"code": "Q14", "severity": "error",
                           "message": f"Request {d.code} links to topics not in this engagement: {', '.join(bad)}",
                           "object_type": "documents", "object_id": str(d.id), "object_code": d.code})
    for r in rows.values():
        bad = [c for c in (r.linked_request_codes or []) if str(c).upper() not in doc_codes]
        if bad:
            issues.append({"code": "Q14", "severity": "error",
                           "message": f"Row {r.code} links to requests that do not exist: {', '.join(bad)}",
                           "object_type": "scoring_row", "object_id": str(r.id), "object_code": r.code})
    # Q16: a step was approved, then reopened, and is not approved again.
    reopened = db.execute(select(AuditEvent.object_id, func.max(AuditEvent.ts)).where(
        AuditEvent.engagement_id == eng.id, AuditEvent.action == "reopen").group_by(AuditEvent.object_id)).all()
    if reopened:
        steps = {str(s.id): s for s in db.execute(select(EngagementStep).where(
            EngagementStep.engagement_id == eng.id)).scalars()}
        for sid, ts in reopened:
            st = steps.get(sid)
            if st is not None and st.status != "Approved":
                issues.append({"code": "Q16", "severity": "warning",
                               "message": f"Step {st.step_no} was reopened on {ts:%Y-%m-%d} after approval and has not "
                                          "been approved again",
                               "object_type": "engagement_steps", "object_id": sid, "object_code": str(st.step_no)})
    # Q08: the latest client workbook must show the same ratings as its run.
    exp = db.execute(select(Export).where(Export.engagement_id == eng.id, Export.kind == "client_workbook")
                     .order_by(Export.version_no.desc())
                     .limit(1)).scalar_one_or_none()
    if exp is not None:
        problem = export_mismatch(db, exp)
        if problem:
            issues.append({"code": "Q08", "severity": "error", "message": f"Export v{exp.version_no}: {problem}",
                           "object_type": "exports", "object_id": str(exp.id), "object_code": exp.filename})
    return issues


def workbook_ratings(data: bytes) -> dict[str, str]:
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True)["Final list"]
    rows = list(ws.iter_rows(values_only=True))
    head = list(rows[0])
    ci, ri = head.index("Row"), head.index("Rating")
    return {str(r[ci]): r[ri] for r in rows[1:] if r and r[ci]}


def export_mismatch(db: Session, exp: Export, data: bytes | None = None) -> str | None:
    """Re-read an exported workbook and compare every rating with its run (Q08)."""
    from . import storage

    run = db.get(Run, exp.run_id)
    want = {r["code"]: r["rating"] for r in (run.results or {}).get("rows", [])}
    try:
        got = workbook_ratings(data if data is not None else storage.get(db, exp.storage_key))
    except Exception as e:  # missing or unreadable file is itself a finding
        return f"the file could not be read back ({type(e).__name__})"
    diff = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
    if diff:
        return f"ratings differ from run #{run.run_no} for {', '.join(diff[:5])}"
    return None


def all_checks(db: Session, eng: Engagement) -> list[dict]:
    snap = build_snapshot(db, eng)
    results = run_engine(snap)
    issues = run_checks(snap, results) + api_checks(db, eng) + workflow_checks(db, eng, results)
    accepted = {
        (a.code, a.object_id): a.reason
        for a in db.execute(
            select(AcceptedWarning).where(AcceptedWarning.engagement_id == eng.id, AcceptedWarning.archived_at.is_(None))
        ).scalars()
    }
    for i in issues:
        key = (i["code"], i.get("object_id"))
        if i["severity"] == "warning" and key in accepted:
            i["accepted"] = True
            i["accepted_reason"] = accepted[key]
    return issues


def blocking(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i["severity"] == "error"]


