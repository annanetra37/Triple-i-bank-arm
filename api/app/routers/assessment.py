"""Layers 1-3, peer selection, grouping, scoring rows, live preview (Epics 7-11)."""

from __future__ import annotations

import uuid

from emt_engine import distance_to_high, layer2_strength, layer3_outcome, render_text, run_engine, score_row, suggested_verdict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, engagement_for, get_db
from ..models import (
    DECISIONS,
    FINAL_ROLES,
    L1_RESULTS,
    SCORE_FIELDS,
    VERDICTS,
    Candidate,
    Citation,
    EngagementPeer,
    LibraryVersion,
    Peer,
    PeerScore,
    ScoringRow,
    Topic,
    TopicAssessment,
    User,
    utcnow,
)
from ..snapshot import build_snapshot
from ..util import apply, check_version, to_dict

router = APIRouter(tags=["assessment"])


def _params(db: Session, eng) -> dict:
    return db.get(LibraryVersion, eng.library_version_id).parameters


@router.get("/engagements/{eid}/topics")
def topics(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    params = _params(db, eng)
    snap = build_snapshot(db, eng)
    peer_scores: dict[str, list[int]] = {}
    for ps in snap["peer_scores"]:
        peer_scores.setdefault(ps["topic_id"], []).append(ps["score"])
    by_id = {t["assessment_id"]: t for t in snap["topics"]}
    lib_topics = {t.id: t for t in db.execute(select(Topic).where(Topic.library_version_id == eng.library_version_id)).scalars()}
    assessments = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid,
                             TopicAssessment.archived_at.is_(None)).order_by(TopicAssessment.code)).scalars().all()
    out = []
    for a in assessments:
        t = lib_topics[a.topic_id]
        st = by_id[str(a.id)]
        l2 = layer2_strength(st, params)
        l3 = layer3_outcome(st, peer_scores.get(str(a.topic_id), []), params)
        out.append(to_dict(a) | {
            "name": t.name, "theme": t.theme, "description": t.description, "preset_role": t.preset_role,
            "s2_relevant": t.s2_relevant, "layer2": l2, "suggested_verdict": suggested_verdict(l2["strength"]),
            "layer3": l3, "citation_count": st["citation_count"],
        })
    cands = db.execute(select(Candidate).where(Candidate.engagement_id == eid, Candidate.archived_at.is_(None))
                       .order_by(Candidate.code)).scalars().all()
    merge_targets = [{"code": c.code, "label": f"Candidate {c.code} · {c.name}"} for c in cands] + [
        {"code": a.code, "label": f"Topic {a.code} · {lib_topics[a.topic_id].name}"}
        for a in assessments if a.is_lead or a.verdict == "Keep"]
    return {"topics": out, "options": {"l1_results": L1_RESULTS, "verdicts": VERDICTS, "final_roles": FINAL_ROLES,
                                       "grouping_rules": params.get("grouping_rules", {}), "merge_targets": merge_targets}}


class AssessmentIn(BaseModel):
    l1_result: str | None = None
    l1_nodes: str | None = None
    l1_risk_channel: str | None = None
    l1_opportunity_channel: str | None = None
    l1_horizon: str | None = None
    l1_rationale: str | None = None
    s1: int | None = None
    s2: int | None = None
    s3: int | None = None
    s4: int | None = None
    s5: int | None = None
    critical_rule_applied: bool | None = None
    critical_signal: str | None = None
    critical_reason: str | None = None
    verdict: str | None = None
    merge_target_code: str | None = None
    l3_override_role: str | None = None
    l3_override_reason_code: str | None = None
    l3_override_text: str | None = None
    candidate_id: uuid.UUID | None = None
    is_lead: bool | None = None
    row_version: int | None = None


@router.patch("/assessments/{aid}")
def update_assessment(aid: uuid.UUID, body: AssessmentIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    a = db.get(TopicAssessment, aid)
    if a is None:
        raise HTTPException(404, "Not found")
    eng = engagement_for(db, user, a.engagement_id, "edit_inputs")
    check_version(a, body.row_version)
    data = body.model_dump(exclude_unset=True)
    data.pop("row_version", None)
    topic = db.get(Topic, a.topic_id)
    reason = (audit.get_context(db).reason or "").strip()

    if "l1_result" in data:
        if topic.preset_role and data["l1_result"] != topic.preset_role:
            raise HTTPException(422, f"{a.code} is preset as {topic.preset_role} by the library and is locked")
        if data["l1_result"] not in L1_RESULTS + [None]:
            raise HTTPException(422, "Unknown Layer 1 result")
        if data["l1_result"] == "Filter out" and not (data.get("l1_rationale") or a.l1_rationale):
            raise HTTPException(422, "Filter out needs a rationale")
    for s in ("s1", "s2", "s3", "s4", "s5"):
        if s in data:
            if data[s] not in (0, 1, 2):
                raise HTTPException(422, "Signals are 0, 1 or 2")
            if data[s] > 0:
                n = db.execute(select(func.count()).select_from(Citation).where(
                    Citation.object_id == a.id, Citation.field == s, Citation.archived_at.is_(None))).scalar()
                if not n:
                    raise HTTPException(422, f"{s.upper()} above 0 needs a citation. Add one first.")
    if data.get("critical_rule_applied") and not (data.get("critical_reason") or a.critical_reason or reason):
        raise HTTPException(422, {"reason_required": ["critical_rule_applied"],
                                  "message": "The critical-topic rule needs a reason"})
    if data.get("critical_rule_applied") and not reason:
        audit.get_context(db).reason = data.get("critical_reason") or a.critical_reason
    if "verdict" in data and data["verdict"]:
        if data["verdict"] not in VERDICTS:
            raise HTTPException(422, "Unknown verdict")
        snap_t = {"s1": a.s1, "s2": a.s2, "s3": a.s3, "s4": a.s4, "s5": a.s5,
                  "critical_rule_applied": a.critical_rule_applied, "critical_signal": a.critical_signal}
        snap_t.update({k: v for k, v in data.items() if k in snap_t})
        sugg = suggested_verdict(layer2_strength(snap_t, _params(db, eng))["strength"])
        if data["verdict"] != sugg and not reason:
            raise HTTPException(422, {"reason_required": ["verdict"],
                                      "message": f"The suggested verdict is {sugg}. A different verdict needs a reason."})
        if data["verdict"] == "Merge" and not (data.get("merge_target_code") or a.merge_target_code):
            raise HTTPException(422, "Merge needs a target candidate or topic")
    if data.get("l3_override_role"):
        if data["l3_override_role"] not in FINAL_ROLES:
            raise HTTPException(422, "Unknown role")
        if not (data.get("l3_override_reason_code") or a.l3_override_reason_code) or not (
                data.get("l3_override_text") or a.l3_override_text):
            raise HTTPException(422, "An override needs a reason code and text")
        if not reason:
            audit.get_context(db).reason = data.get("l3_override_text") or a.l3_override_text
    if "candidate_id" in data and data["candidate_id"]:
        c = db.get(Candidate, data["candidate_id"])
        if c is None or c.engagement_id != a.engagement_id:
            raise HTTPException(422, "Unknown candidate")
    apply(a, data, set(AssessmentIn.model_fields))
    db.flush()
    if {"verdict", "merge_target_code", "candidate_id", "is_lead"} & set(data):
        from .valuechain import sync_subtopics
        sync_subtopics(db, a.engagement_id)
    return to_dict(a)


# --------------------------------------------------------------------------- peers


@router.get("/engagements/{eid}/peers")
def peers(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    lib_peers = db.execute(select(Peer).where(Peer.library_version_id == eng.library_version_id,
                           Peer.archived_at.is_(None)).order_by(Peer.name)).scalars().all()
    selected = {p.peer_id: p for p in db.execute(select(EngagementPeer).where(
        EngagementPeer.engagement_id == eid, EngagementPeer.archived_at.is_(None))).scalars()}
    scores = db.execute(select(PeerScore, Topic.code).join(Topic, Topic.id == PeerScore.topic_id).where(
        PeerScore.peer_id.in_([p.id for p in lib_peers]), PeerScore.archived_at.is_(None))).all() if lib_peers else []
    return {
        "peers": [to_dict(p) | {"selected": p.id in selected,
                                "selection_reason": selected[p.id].reason if p.id in selected else None}
                  for p in lib_peers],
        "scores": [to_dict(s) | {"topic_code": code} for s, code in scores],
    }


class PeerSelIn(BaseModel):
    peer_id: uuid.UUID
    reason: str


@router.post("/engagements/{eid}/peers")
def select_peer(eid: uuid.UUID, body: PeerSelIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    if not body.reason.strip():
        raise HTTPException(422, "Each peer needs a reason")
    n = db.execute(select(func.count()).select_from(EngagementPeer).where(
        EngagementPeer.engagement_id == eid, EngagementPeer.archived_at.is_(None))).scalar()
    if n >= 6:
        raise HTTPException(422, "Choose 4-6 peers: there are already 6")
    db.add(EngagementPeer(tenant_id=eng.tenant_id, engagement_id=eid, peer_id=body.peer_id, reason=body.reason))
    return {"ok": True, "selected": n + 1}


@router.delete("/engagements/{eid}/peers/{pid}")
def unselect_peer(eid: uuid.UUID, pid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid, "edit_inputs")
    reason = (audit.get_context(db).reason or "").strip()
    if not reason:
        raise HTTPException(422, {"reason_required": ["peer"], "message": "Removing a peer needs a reason"})
    for p in db.execute(select(EngagementPeer).where(EngagementPeer.engagement_id == eid,
                        EngagementPeer.peer_id == pid, EngagementPeer.archived_at.is_(None))).scalars():
        p.archived_at, p.archived_by, p.archive_reason = utcnow(), user.id, reason
    return {"ok": True}


# --------------------------------------------------------------------------- candidates and rows


class CandidateIn(BaseModel):
    name: str | None = None
    side: str | None = None
    rule_code: str | None = None
    kept_apart_note: str | None = None
    row_version: int | None = None


def _sync_rows(db: Session, c: Candidate):
    """One scoring row per side: risks and opportunities are never netted (US-10.2)."""
    wanted = {"Risk": ["risk"], "Opportunity": ["opportunity"], "Both": ["risk", "opportunity"]}[c.side]
    existing = {r.side: r for r in db.execute(select(ScoringRow).where(ScoringRow.candidate_id == c.id)).scalars()}
    reason = audit.get_context(db).reason
    for side in ("risk", "opportunity"):
        r = existing.get(side)
        if side in wanted:
            if r is None:
                db.add(ScoringRow(tenant_id=c.tenant_id, engagement_id=c.engagement_id, candidate_id=c.id,
                                  code=f"{c.code}-{'R' if side == 'risk' else 'O'}", side=side))
            elif r.archived_at is not None:
                r.archived_at = None
        elif r is not None and r.archived_at is None:
            r.archived_at, r.archive_reason = utcnow(), reason or "Candidate side changed"


@router.get("/engagements/{eid}/candidates")
def candidates(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    cs = db.execute(select(Candidate).where(Candidate.engagement_id == eid, Candidate.archived_at.is_(None))
                    .order_by(Candidate.code)).scalars().all()
    topics = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid,
                        TopicAssessment.candidate_id.is_not(None))).scalars().all()
    return [to_dict(c) | {"topics": [{"assessment_id": str(t.id), "code": t.code, "is_lead": t.is_lead}
                                     for t in topics if t.candidate_id == c.id]} for c in cs]


@router.post("/engagements/{eid}/candidates")
def create_candidate(eid: uuid.UUID, body: CandidateIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    if body.side not in ("Risk", "Opportunity", "Both"):
        raise HTTPException(422, "Side must be Risk, Opportunity or Both")
    n = db.execute(select(func.count()).select_from(Candidate).where(Candidate.engagement_id == eid)).scalar() + 1
    c = Candidate(tenant_id=eng.tenant_id, engagement_id=eid, code=f"T{n:02d}", name=body.name or f"Candidate {n}",
                  side=body.side, rule_code=body.rule_code, kept_apart_note=body.kept_apart_note)
    db.add(c)
    db.flush()
    _sync_rows(db, c)
    db.flush()
    return to_dict(c)


@router.patch("/candidates/{cid}")
def update_candidate(cid: uuid.UUID, body: CandidateIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    c = db.get(Candidate, cid)
    engagement_for(db, user, c.engagement_id, "edit_inputs")
    check_version(c, body.row_version)
    data = body.model_dump(exclude_unset=True)
    if "side" in data and data["side"] not in ("Risk", "Opportunity", "Both"):
        raise HTTPException(422, "Side must be Risk, Opportunity or Both")
    apply(c, data, {"name", "side", "rule_code", "kept_apart_note"})
    db.flush()
    _sync_rows(db, c)
    db.flush()
    return to_dict(c)


@router.get("/engagements/{eid}/rows")
def rows(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    params = _params(db, eng)
    snap = build_snapshot(db, eng)
    by_id = {r["id"]: r for r in snap["rows"]}
    cands = {c.id: c for c in db.execute(select(Candidate).where(Candidate.engagement_id == eid)).scalars()}
    rs = db.execute(select(ScoringRow).where(ScoringRow.engagement_id == eid, ScoringRow.archived_at.is_(None))
                    .order_by(ScoringRow.code)).scalars().all()
    return {
        "rows": [to_dict(r) | {"candidate_code": cands[r.candidate_id].code, "candidate_name": cands[r.candidate_id].name,
                               "preview": score_row(by_id[str(r.id)], params),
                               "distance_to_high": distance_to_high(by_id[str(r.id)], params),
                               "open_requests": by_id[str(r.id)]["open_requests"]} for r in rs],
        "parameters": {k: params[k] for k in ("likelihood_weights", "magnitude_weights", "thresholds", "anchors",
                                               "financial_anchor_pct_pbt") if k in params},
    }


class RowIn(BaseModel):
    source_topic_id: uuid.UUID | None = None
    event_basis: str | None = None
    historical: int | None = None
    occurrence_short: int | None = None
    occurrence_medium: int | None = None
    occurrence_long: int | None = None
    reach: int | None = None
    business_lines: int | None = None
    own_operations: int | None = None
    momentum: int | None = None
    financial: int | None = None
    strategic: int | None = None
    regulatory: int | None = None
    operational: int | None = None
    reputational: int | None = None
    chosen_horizon: str | None = None
    event_description: str | None = None
    rationale: str | None = None
    provisional: bool | None = None
    provisional_reason: str | None = None
    linked_request_codes: list[str] | None = None
    row_version: int | None = None


@router.patch("/rows/{rid}")
def update_row(rid: uuid.UUID, body: RowIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(ScoringRow, rid)
    if r is None:
        raise HTTPException(404, "Not found")
    eng = engagement_for(db, user, r.engagement_id, "edit_inputs")
    check_version(r, body.row_version)
    data = body.model_dump(exclude_unset=True)
    for f in SCORE_FIELDS:
        if f in data and data[f] is not None and data[f] not in (1, 2, 3, 4, 5):
            raise HTTPException(422, f"{f} must be 1-5 or blank")
    if "chosen_horizon" in data and data["chosen_horizon"] not in (None, "short", "medium", "long"):
        raise HTTPException(422, "Horizon must be short, medium or long")
    if data.get("chosen_horizon"):
        snap = build_snapshot(db, eng)
        cur = next(x for x in snap["rows"] if x["id"] == str(r.id))
        proposed = score_row(cur, _params(db, eng))["proposed_horizon"]
        if data["chosen_horizon"] != proposed and not (audit.get_context(db).reason or "").strip():
            raise HTTPException(422, {"reason_required": ["chosen_horizon"],
                                      "message": f"The proposed horizon is {proposed}. Overriding needs a reason."})
    if data.get("provisional") and not (data.get("provisional_reason") or r.provisional_reason):
        raise HTTPException(422, "A provisional row needs a reason")
    if data.get("event_basis") and data["event_basis"] not in ("forward", "historical_forward"):
        raise HTTPException(422, "Event basis must be forward or historical_forward")
    apply(r, data, set(RowIn.model_fields) - {"row_version"})
    db.flush()
    return to_dict(r)


class DecisionIn(BaseModel):
    decision: str | None
    decision_rationale: str | None = None
    decision_maker: str | None = None
    row_version: int | None = None


@router.post("/rows/{rid}/decision")
def decide_row(rid: uuid.UUID, body: DecisionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Workshop decision for a Medium row (US-13.2): who decided what, when and why."""
    r = db.get(ScoringRow, rid)
    if r is None:
        raise HTTPException(404, "Not found")
    engagement_for(db, user, r.engagement_id, "edit_inputs")
    check_version(r, body.row_version)
    if body.decision is not None:
        if body.decision not in DECISIONS:
            raise HTTPException(422, f"Decision must be one of: {', '.join(DECISIONS)}")
        if not (body.decision_rationale or "").strip() or not (body.decision_maker or "").strip():
            raise HTTPException(422, "A decision needs the decision maker and a rationale")
    r.decision = body.decision
    r.decision_rationale = body.decision_rationale if body.decision else None
    r.decision_maker = body.decision_maker if body.decision else None
    r.decided_at = utcnow() if body.decision else None
    db.flush()
    return to_dict(r)


class RenderIn(BaseModel):
    text: str
    row_id: uuid.UUID | None = None


@router.post("/engagements/{eid}/render-text")
def render_preview(eid: uuid.UUID, body: RenderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Show a rationale with its placeholders filled from the current inputs (US-11.8)."""
    eng = engagement_for(db, user, eid)
    snap = build_snapshot(db, eng)
    results = run_engine(snap)
    text, unknown = render_text(body.text, results, snap, str(body.row_id) if body.row_id else None)
    return {"text": text, "unknown": unknown}


class PreviewIn(BaseModel):
    row: dict


@router.post("/engagements/{eid}/preview")
def preview(eid: uuid.UUID, body: PreviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Live preview of L per horizon, M, score and rating, using the pure engine (US-11.1)."""
    eng = engagement_for(db, user, eid)
    params = _params(db, eng)
    return score_row(body.row, params) | {"distance_to_high": distance_to_high(body.row, params)}
