"""Value-chain map (US-7.1), evidence gaps (US-8.4) and sub-topics following their lead (US-10.3)."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, engagement_for, get_db
from ..models import (
    Candidate,
    Document,
    Engagement,
    LibraryVersion,
    Topic,
    TopicAssessment,
    User,
    ValueChainNode,
    utcnow,
)
from ..util import apply, check_version, to_dict

router = APIRouter(tags=["value chain"])

# Standard template. Names are working labels for a commercial bank; the library can replace them
# (parameters["value_chain"]) when the V15 template is imported.
DEFAULT_VALUE_CHAIN: list[tuple[str, str, str]] = [
    ("U1", "Upstream", "Retail and corporate depositors"),
    ("U2", "Upstream", "Wholesale and IFI funding (credit lines, bonds)"),
    ("U3", "Upstream", "Shareholders and capital providers"),
    ("U4", "Upstream", "IT, data and software suppliers"),
    ("U5", "Upstream", "Premises, energy and facilities suppliers"),
    ("U6", "Upstream", "Outsourced services (cash, security, call centre)"),
    ("U7", "Upstream", "Correspondent banks and payment networks"),
    ("U8", "Upstream", "Credit bureaus, rating agencies and data providers"),
    ("C1", "Core", "Governance and board oversight"),
    ("C2", "Core", "Risk management (credit, market, liquidity, operational)"),
    ("C3", "Core", "Credit origination and underwriting"),
    ("C4", "Core", "Treasury and asset-liability management"),
    ("C5", "Core", "Branch network and operations"),
    ("C6", "Core", "Digital channels and IT operations"),
    ("C7", "Core", "People, culture and HR"),
    ("C8", "Core", "Compliance, AML and conduct"),
    ("C9", "Core", "Product design and pricing"),
    ("C10", "Core", "Own facilities, energy use and emissions"),
    ("D1", "Downstream", "Mortgage borrowers"),
    ("D2", "Downstream", "Consumer and card borrowers"),
    ("D3", "Downstream", "Micro and SME borrowers"),
    ("D4", "Downstream", "Large corporate borrowers"),
    ("D5", "Downstream", "Agriculture borrowers"),
    ("D6", "Downstream", "Energy, mining and utilities clients"),
    ("D7", "Downstream", "Real estate and construction clients"),
    ("D8", "Downstream", "Trade finance and guarantees clients"),
    ("D9", "Downstream", "Deposit, payment and remittance customers"),
    ("D10", "Downstream", "Investment and insurance product clients"),
    ("D11", "Downstream", "Communities and financial inclusion"),
]
STAGES = ["Upstream", "Core", "Downstream"]
PASSING = {"Pass", "Pass - conditional", "Enabler", "Core"}
NODE_RE = re.compile(r"\b([UCD])(\d{1,2})(?:\s*[-–]\s*\1?(\d{1,2}))?\b", re.I)


def template(db: Session, eng: Engagement) -> list[tuple[str, str, str]]:
    params = db.get(LibraryVersion, eng.library_version_id).parameters or {}
    tpl = params.get("value_chain")
    if tpl:
        return [(n["code"], n["stage"], n["name"]) for n in tpl]
    return DEFAULT_VALUE_CHAIN


def ensure_nodes(db: Session, eng: Engagement) -> list[ValueChainNode]:
    nodes = db.execute(select(ValueChainNode).where(ValueChainNode.engagement_id == eng.id)).scalars().all()
    have = {n.code for n in nodes}
    for i, (code, stage, name) in enumerate(template(db, eng)):
        if code not in have:
            n = ValueChainNode(tenant_id=eng.tenant_id, engagement_id=eng.id, code=code, stage=stage, name=name, sort=i)
            db.add(n)
            nodes.append(n)
    db.flush()
    return sorted(nodes, key=lambda n: (STAGES.index(n.stage) if n.stage in STAGES else 9, n.sort))


def parse_nodes(text: str | None) -> list[str]:
    """'C1-C4, D3' -> ['C1', 'C2', 'C3', 'C4', 'D3']."""
    out = set()
    for stage, a, b in NODE_RE.findall(text or ""):
        lo, hi = int(a), int(b or a)
        for i in range(min(lo, hi), max(lo, hi) + 1):
            out.add(f"{stage.upper()}{i}")
    return sorted(out, key=lambda c: ("UCD".index(c[0]), int(c[1:])))


@router.get("/engagements/{eid}/value-chain")
def value_chain(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    nodes = ensure_nodes(db, eng)
    ass = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid,
                     TopicAssessment.archived_at.is_(None))).scalars().all()
    names = {t.id: t.name for t in db.execute(select(Topic).where(Topic.library_version_id == eng.library_version_id)).scalars()}
    per: dict[str, dict] = {n.code: {"all": [], "passing": []} for n in nodes}
    unmapped = []
    for a in ass:
        codes = parse_nodes(a.l1_nodes)
        if not codes and a.l1_result in PASSING:
            unmapped.append({"code": a.code, "name": names.get(a.topic_id)})
        for c in codes:
            if c in per:
                item = {"code": a.code, "name": names.get(a.topic_id), "result": a.l1_result}
                per[c]["all"].append(item)
                if a.l1_result in PASSING:
                    per[c]["passing"].append(item)
    return {
        "stages": STAGES,
        "nodes": [to_dict(n) | {"topics": per[n.code]["all"], "passing_count": len(per[n.code]["passing"]),
                                "topic_count": len(per[n.code]["all"])} for n in nodes],
        "passing_without_nodes": unmapped,
    }


class NodeIn(BaseModel):
    name: str | None = None
    facts: str | None = None
    applicable: bool | None = None
    row_version: int | None = None


@router.patch("/value-chain-nodes/{nid}")
def update_node(nid: uuid.UUID, body: NodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = db.get(ValueChainNode, nid)
    if n is None:
        raise HTTPException(404, "Node not found")
    engagement_for(db, user, n.engagement_id, "edit_inputs")
    check_version(n, body.row_version)
    apply(n, body.model_dump(exclude_unset=True), {"name", "facts", "applicable"})
    db.flush()
    return to_dict(n)


# --------------------------------------------------------------------------- sub-topics (US-10.3)


def lead_candidate(db: Session, eid: uuid.UUID, target: str | None) -> uuid.UUID | None:
    """The candidate a merge target points at: a candidate code, or the candidate of a lead topic."""
    if not target:
        return None
    t = target.strip().upper()
    c = db.execute(select(Candidate).where(Candidate.engagement_id == eid, Candidate.archived_at.is_(None),
                   Candidate.code == t)).scalar_one_or_none()
    if c:
        return c.id
    a = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid, TopicAssessment.code == t,
                   TopicAssessment.archived_at.is_(None))).scalar_one_or_none()
    return a.candidate_id if a else None


def sync_subtopics(db: Session, eid: uuid.UUID) -> list[dict]:
    """Every topic merged into a lead follows the lead's candidate, as a non-lead member."""
    subs = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid,
                      TopicAssessment.archived_at.is_(None), TopicAssessment.verdict == "Merge")).scalars().all()
    changed = []
    ctx = audit.get_context(db)
    saved = ctx.reason
    try:
        for a in subs:
            cand = lead_candidate(db, eid, a.merge_target_code)
            if cand is None or (a.candidate_id == cand and not a.is_lead):
                continue
            ctx.reason = saved or f"Sub-topic follows its lead {a.merge_target_code} automatically (US-10.3)"
            old = a.candidate_id
            a.candidate_id, a.is_lead = cand, False
            changed.append({"code": a.code, "from": str(old) if old else None, "to": str(cand)})
        db.flush()
    finally:
        ctx.reason = saved
    return changed


@router.post("/engagements/{eid}/subtopics/sync")
def sync(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid, "edit_inputs")
    return {"changed": sync_subtopics(db, eid)}


# --------------------------------------------------------------------------- evidence gaps (US-8.4)

OPEN = {"Not requested", "Requested", "Partially received", "Not available"}


@router.get("/engagements/{eid}/evidence-gaps")
def evidence_gaps(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Topics with a gap note or linked requests that are not (fully) received."""
    eng = engagement_for(db, user, eid)
    docs = db.execute(select(Document).where(Document.engagement_id == eid, Document.archived_at.is_(None))).scalars().all()
    by_topic: dict[str, list[Document]] = {}
    for d in docs:
        for code in d.linked_topic_codes or []:
            by_topic.setdefault(code, []).append(d)
    names = {t.id: t.name for t in db.execute(select(Topic).where(Topic.library_version_id == eng.library_version_id)).scalars()}
    out = []
    for a in db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eid,
                        TopicAssessment.archived_at.is_(None)).order_by(TopicAssessment.code)).scalars():
        linked = by_topic.get(a.code, [])
        open_items = [d for d in linked if d.status in OPEN]
        if a.evidence_gap_note or open_items:
            out.append({"topic_id": str(a.id), "code": a.code, "name": names.get(a.topic_id), "note": a.evidence_gap_note,
                        "requests": [{"id": str(d.id), "code": d.code, "title": d.title, "status": d.status,
                                      "priority": d.priority, "due_at": d.due_at.isoformat() if d.due_at else None}
                                     for d in linked],
                        "open": len(open_items)})
    return out


class GapLinkIn(BaseModel):
    document_id: uuid.UUID | None = None   # link an existing request item ...
    title: str | None = None               # ... or create a new one for this gap
    purpose: str | None = None
    priority: str = "High"
    note: str | None = None


@router.post("/assessments/{aid}/evidence-gap")
def link_gap(aid: uuid.UUID, body: GapLinkIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(TopicAssessment, aid)
    if a is None:
        raise HTTPException(404, "Topic not found")
    eng = engagement_for(db, user, a.engagement_id, "edit_inputs")
    if body.note is not None:
        a.evidence_gap_note = body.note.strip() or None
    doc = None
    if body.document_id:
        doc = db.get(Document, body.document_id)
        if doc is None or doc.engagement_id != eng.id:
            raise HTTPException(422, "Pick a request item from this engagement")
    elif body.title:
        n = len(db.execute(select(Document.id).where(Document.engagement_id == eng.id)).all()) + 1
        code = f"G{n:02d}"
        while db.execute(select(Document.id).where(Document.engagement_id == eng.id, Document.code == code)).first():
            n += 1
            code = f"G{n:02d}"
        doc = Document(tenant_id=eng.tenant_id, engagement_id=eng.id, code=code, title=body.title.strip(),
                       purpose=body.purpose or f"Evidence gap for {a.code}", priority=body.priority,
                       status="Requested", requested_at=utcnow(), linked_topic_codes=[])
        db.add(doc)
    if doc is not None and a.code not in (doc.linked_topic_codes or []):
        doc.linked_topic_codes = list(doc.linked_topic_codes or []) + [a.code]
    db.flush()
    return {"ok": True, "document": to_dict(doc) if doc else None, "note": a.evidence_gap_note}
