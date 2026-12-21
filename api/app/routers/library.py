"""Library: versions, topics, parameters, peers, request templates (Epic 3)."""

from __future__ import annotations

import uuid

from emt_engine import validate_parameters
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import current_user, get_db, require
from ..models import LibraryVersion, Peer, PeerScore, RequestTemplate, Requirement, Topic, User, utcnow
from ..util import apply, check_version, to_dict

router = APIRouter(prefix="/library", tags=["library"])


def _draft(db: Session, vid: uuid.UUID) -> LibraryVersion:
    v = db.get(LibraryVersion, vid)
    if v is None:
        raise HTTPException(404, "Library version not found")
    if v.status != "Draft":
        raise HTTPException(409, "Published versions are read-only. Create a new draft version.")
    return v


@router.get("/versions")
def versions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(LibraryVersion).order_by(LibraryVersion.created_at.desc())).scalars().all()
    return [to_dict(v, {"parameters"}) for v in rows]


@router.get("/versions/{vid}")
def version_detail(vid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = db.get(LibraryVersion, vid)
    if v is None:
        raise HTTPException(404, "Not found")
    topics = db.execute(select(Topic).where(Topic.library_version_id == vid, Topic.archived_at.is_(None))
                        .order_by(Topic.code)).scalars().all()
    req_counts = dict(db.execute(select(Requirement.topic_id, func.count()).where(
        Requirement.library_version_id == vid, Requirement.archived_at.is_(None)).group_by(Requirement.topic_id)).all())
    std_counts = dict(db.execute(select(Requirement.standard, func.count()).where(
        Requirement.library_version_id == vid, Requirement.archived_at.is_(None)).group_by(Requirement.standard)).all())
    peers = db.execute(select(Peer).where(Peer.library_version_id == vid, Peer.archived_at.is_(None))
                       .order_by(Peer.name)).scalars().all()
    scores = db.execute(select(PeerScore).where(PeerScore.peer_id.in_([p.id for p in peers]),
                                                PeerScore.archived_at.is_(None))).scalars().all() if peers else []
    reqs = db.execute(select(RequestTemplate).where(RequestTemplate.library_version_id == vid)
                      .order_by(RequestTemplate.code)).scalars().all()
    return {
        "version": to_dict(v),
        "parameter_problems": validate_parameters(v.parameters),
        "topics": [to_dict(t) | {"disclosure_count": req_counts.get(t.id, 0)} for t in topics],
        "requirement_counts_by_standard": std_counts,
        "peers": [to_dict(p) for p in peers],
        "peer_scores": [to_dict(s) for s in scores],
        "request_templates": [to_dict(r) for r in reqs],
    }


@router.get("/versions/{vid}/requirements")
def requirements(vid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Requirement, Topic.code).join(Topic, Topic.id == Requirement.topic_id)
                      .where(Requirement.library_version_id == vid).order_by(Requirement.code)).all()
    return [to_dict(r) | {"topic_code": code} for r, code in rows]


class DraftIn(BaseModel):
    code: str
    from_version_id: uuid.UUID


@router.post("/versions")
def create_draft(body: DraftIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Clone a version into a new Draft."""
    require(db, user, "edit_library")
    src = db.get(LibraryVersion, body.from_version_id)
    if src is None:
        raise HTTPException(404, "Source version not found")
    if db.execute(select(LibraryVersion).where(LibraryVersion.code == body.code)).first():
        raise HTTPException(409, "Code already used")
    new = LibraryVersion(code=body.code, status="Draft", parameters=src.parameters)
    db.add(new)
    db.flush()
    topic_map = {}
    for t in db.execute(select(Topic).where(Topic.library_version_id == src.id)).scalars():
        nt = Topic(library_version_id=new.id, code=t.code, name=t.name, theme=t.theme, description=t.description,
                   preset_role=t.preset_role, s2_relevant=t.s2_relevant, archived_at=t.archived_at)
        db.add(nt)
        db.flush()
        topic_map[t.id] = nt.id
    for r in db.execute(select(Requirement).where(Requirement.library_version_id == src.id)).scalars():
        db.add(Requirement(library_version_id=new.id, code=r.code, standard=r.standard, paragraph=r.paragraph,
                           text=r.text, lens=r.lens, topic_id=topic_map[r.topic_id]))
    for r in db.execute(select(RequestTemplate).where(RequestTemplate.library_version_id == src.id)).scalars():
        db.add(RequestTemplate(library_version_id=new.id, code=r.code, title=r.title, purpose=r.purpose, priority=r.priority))
    for p in db.execute(select(Peer).where(Peer.library_version_id == src.id)).scalars():
        np = Peer(library_version_id=new.id, name=p.name, country=p.country, report_year=p.report_year,
                  report_title=p.report_title, method_note=p.method_note)
        db.add(np)
        db.flush()
        for s in db.execute(select(PeerScore).where(PeerScore.peer_id == p.id)).scalars():
            db.add(PeerScore(peer_id=np.id, topic_id=topic_map[s.topic_id], score=s.score, citation=s.citation, page=s.page))
    db.flush()
    return to_dict(new)


class ParamsIn(BaseModel):
    parameters: dict
    row_version: int | None = None


@router.put("/versions/{vid}/parameters")
def update_parameters(vid: uuid.UUID, body: ParamsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    v = _draft(db, vid)
    check_version(v, body.row_version)
    problems = validate_parameters(body.parameters)
    if problems:
        raise HTTPException(422, "; ".join(problems))
    v.parameters = body.parameters
    db.flush()
    return to_dict(v)


class PublishIn(BaseModel):
    change_notes: str


@router.post("/versions/{vid}/publish")
def publish(vid: uuid.UUID, body: PublishIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    v = _draft(db, vid)
    if not body.change_notes.strip():
        raise HTTPException(422, "Change notes are required")
    problems = validate_parameters(v.parameters)
    if problems:
        raise HTTPException(422, "; ".join(problems))
    v.change_notes = body.change_notes
    v.status = "Published"
    v.published_at = utcnow()
    db.flush()
    return to_dict(v)


@router.post("/versions/{vid}/retire")
def retire(vid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    v = db.get(LibraryVersion, vid)
    if v.status != "Published":
        raise HTTPException(409, "Only published versions can be retired")
    v.status = "Retired"
    return to_dict(v)


class TopicIn(BaseModel):
    code: str | None = None
    name: str | None = None
    theme: str | None = None
    description: str | None = None
    preset_role: str | None = None
    s2_relevant: bool | None = None
    row_version: int | None = None


@router.post("/versions/{vid}/topics")
def add_topic(vid: uuid.UUID, body: TopicIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    _draft(db, vid)
    if not body.code or not body.name:
        raise HTTPException(422, "Code and name are required")
    t = Topic(library_version_id=vid, code=body.code, name=body.name, theme=body.theme or "Other",
              description=body.description, preset_role=body.preset_role, s2_relevant=bool(body.s2_relevant))
    db.add(t)
    db.flush()
    return to_dict(t)


@router.patch("/topics/{tid}")
def edit_topic(tid: uuid.UUID, body: TopicIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    t = db.get(Topic, tid)
    _draft(db, t.library_version_id)
    check_version(t, body.row_version)
    apply(t, body.model_dump(exclude_unset=True), {"name", "theme", "description", "preset_role", "s2_relevant"})
    db.flush()
    return to_dict(t)


class PeerIn(BaseModel):
    name: str
    country: str | None = None
    report_year: int
    report_title: str | None = None
    method_note: str | None = None


@router.post("/versions/{vid}/peers")
def add_peer(vid: uuid.UUID, body: PeerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    _draft(db, vid)
    p = Peer(library_version_id=vid, **body.model_dump())
    db.add(p)
    db.flush()
    return to_dict(p)


class PeerScoreIn(BaseModel):
    topic_id: uuid.UUID
    score: int
    citation: str | None = None
    page: str | None = None


@router.put("/peers/{pid}/scores")
def set_peer_score(pid: uuid.UUID, body: PeerScoreIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require(db, user, "edit_library")
    p = db.get(Peer, pid)
    _draft(db, p.library_version_id)
    if body.score not in (0, 1, 2):
        raise HTTPException(422, "Peer score must be 0, 1 or 2")
    if body.score > 0 and not (body.citation and body.page):
        raise HTTPException(422, "A peer score above 0 needs a citation and page")
    s = db.execute(select(PeerScore).where(PeerScore.peer_id == pid, PeerScore.topic_id == body.topic_id)).scalar_one_or_none()
    if s is None:
        s = PeerScore(peer_id=pid, topic_id=body.topic_id, score=body.score, citation=body.citation, page=body.page)
        db.add(s)
    else:
        s.score, s.citation, s.page = body.score, body.citation, body.page
    db.flush()
    return to_dict(s)




def _flatten(d, prefix=""):
    out = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out |= _flatten(v, key + ".")
        else:
            out[key] = v
    return out


@router.get("/versions/{a_id}/diff/{b_id}")
def diff_versions(a_id: uuid.UUID, b_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What changed between two library versions: topics, requirements, peers and parameters (US-3.11)."""
    a, b = db.get(LibraryVersion, a_id), db.get(LibraryVersion, b_id)
    if a is None or b is None:
        raise HTTPException(404, "Library version not found")

    def topics(v):
        return {t.code: t for t in db.execute(select(Topic).where(Topic.library_version_id == v.id,
                                                                  Topic.archived_at.is_(None))).scalars()}

    ta, tb = topics(a), topics(b)
    t_fields = ("name", "theme", "description", "preset_role", "s2_relevant")
    topic_changes = [{"code": c, "changes": [{"field": f, "before": getattr(ta[c], f), "after": getattr(tb[c], f)}
                                             for f in t_fields if getattr(ta[c], f) != getattr(tb[c], f)]}
                     for c in sorted(set(ta) & set(tb))]

    def reqs(v, tmap):
        names = {t.id: t.code for t in tmap.values()}
        return {(r.code): (r, names.get(r.topic_id)) for r in db.execute(
            select(Requirement).where(Requirement.library_version_id == v.id)).scalars()}

    ra, rb = reqs(a, ta), reqs(b, tb)
    req_changed = []
    for c in sorted(set(ra) & set(rb)):
        (x, xt), (y, yt) = ra[c], rb[c]
        ch = [{"field": f, "before": getattr(x, f), "after": getattr(y, f)}
              for f in ("standard", "paragraph", "text", "lens") if getattr(x, f) != getattr(y, f)]
        if xt != yt:
            ch.append({"field": "topic", "before": xt, "after": yt})
        if ch:
            req_changed.append({"code": c, "changes": ch})

    def peers(v, tmap):
        names = {t.id: t.code for t in tmap.values()}
        out = {}
        for p in db.execute(select(Peer).where(Peer.library_version_id == v.id)).scalars():
            sc = {names.get(s.topic_id): s.score for s in db.execute(
                select(PeerScore).where(PeerScore.peer_id == p.id, PeerScore.archived_at.is_(None))).scalars()}
            out[p.name] = {"report_year": p.report_year, "scores": sc}
        return out

    pa, pb = peers(a, ta), peers(b, tb)
    peer_changed = []
    for n in sorted(set(pa) & set(pb)):
        sa, sb = pa[n]["scores"], pb[n]["scores"]
        ch = [{"topic": t, "before": sa.get(t), "after": sb.get(t)} for t in sorted(set(sa) | set(sb), key=str)
              if sa.get(t) != sb.get(t)]
        if ch or pa[n]["report_year"] != pb[n]["report_year"]:
            peer_changed.append({"name": n, "report_year": [pa[n]["report_year"], pb[n]["report_year"]], "scores": ch})
    fa, fb = _flatten(a.parameters), _flatten(b.parameters)
    return {
        "a": {"id": str(a.id), "code": a.code, "status": a.status},
        "b": {"id": str(b.id), "code": b.code, "status": b.status, "change_notes": b.change_notes},
        "topics": {"added": [{"code": c, "name": tb[c].name} for c in sorted(set(tb) - set(ta))],
                   "removed": [{"code": c, "name": ta[c].name} for c in sorted(set(ta) - set(tb))],
                   "changed": [t for t in topic_changes if t["changes"]]},
        "requirements": {"added": [{"code": c, "standard": rb[c][0].standard, "paragraph": rb[c][0].paragraph,
                                    "topic": rb[c][1]} for c in sorted(set(rb) - set(ra))],
                         "removed": [{"code": c, "standard": ra[c][0].standard, "paragraph": ra[c][0].paragraph}
                                     for c in sorted(set(ra) - set(rb))],
                         "changed": req_changed},
        "peers": {"added": sorted(set(pb) - set(pa)), "removed": sorted(set(pa) - set(pb)), "changed": peer_changed},
        "parameters": [{"key": k, "before": fa.get(k), "after": fb.get(k)} for k in sorted(set(fa) | set(fb))
                       if fa.get(k) != fb.get(k)],
    }
