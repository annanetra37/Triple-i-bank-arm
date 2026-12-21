"""Funding sources (US-6.5): register each funding line, tag it, allocate it to ONE opportunity row."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import current_user, engagement_for, get_db
from ..models import FUNDING_TAGS, Candidate, FundingSource, LoanDataset, ScoringRow, User
from ..util import apply, check_version, to_dict

router = APIRouter(tags=["funding"])


def _guess_tag(label: str) -> str:
    low = label.lower()
    if any(w in low for w in ("green", "climate", "energy", "eco", "renewable")):
        return "Green"
    if any(w in low for w in ("sme", "msme", "micro", "small")):
        return "MSME"
    return "Other"


def sync_row_codes(db: Session, eid: uuid.UUID) -> None:
    """Keep ScoringRow.funding_sources (read by check Q12 and the run) equal to the allocations."""
    srcs = db.execute(select(FundingSource).where(FundingSource.engagement_id == eid,
                                                  FundingSource.archived_at.is_(None))).scalars().all()
    by_row: dict[uuid.UUID, list[str]] = {}
    for s in srcs:
        if s.allocated_row_id:
            by_row.setdefault(s.allocated_row_id, []).append(s.code)
    rows = db.execute(select(ScoringRow).where(ScoringRow.engagement_id == eid)).scalars().all()
    for r in rows:
        want = sorted(by_row.get(r.id, []))
        if sorted(r.funding_sources or []) != want:
            r.funding_sources = want


def _payload(db: Session, eid: uuid.UUID) -> dict:
    srcs = db.execute(select(FundingSource).where(FundingSource.engagement_id == eid,
                                                  FundingSource.archived_at.is_(None))
                      .order_by(FundingSource.code)).scalars().all()
    cands = {c.id: c for c in db.execute(select(Candidate).where(Candidate.engagement_id == eid)).scalars()}
    rows = db.execute(select(ScoringRow).where(ScoringRow.engagement_id == eid, ScoringRow.archived_at.is_(None),
                                               ScoringRow.side == "opportunity").order_by(ScoringRow.code)).scalars()
    opp = [{"id": str(r.id), "code": r.code, "name": cands[r.candidate_id].name if r.candidate_id in cands else ""}
           for r in rows]
    names = {o["id"]: o["code"] for o in opp}
    return {"tags": FUNDING_TAGS, "opportunity_rows": opp,
            "sources": [to_dict(s) | {"allocated_row_code": names.get(str(s.allocated_row_id))} for s in srcs]}


@router.get("/engagements/{eid}/funding-sources")
def list_sources(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    return _payload(db, eid)


class SourceIn(BaseModel):
    code: str | None = None
    name: str | None = None
    tag: str | None = None
    amount: int | None = None
    note: str | None = None
    allocated_row_id: uuid.UUID | None = None
    row_version: int | None = None


def _validate(db: Session, eid: uuid.UUID, data: dict) -> None:
    if "tag" in data and data["tag"] not in FUNDING_TAGS:
        raise HTTPException(422, f"Tag must be one of {', '.join(FUNDING_TAGS)}")
    rid = data.get("allocated_row_id")
    if rid:
        r = db.get(ScoringRow, rid)
        if r is None or r.engagement_id != eid or r.archived_at is not None:
            raise HTTPException(422, "Pick a scoring row of this engagement")
        if r.side != "opportunity":
            raise HTTPException(422, "Funding sources can only be allocated to opportunity rows")


@router.post("/engagements/{eid}/funding-sources")
def create_source(eid: uuid.UUID, body: SourceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    data = body.model_dump(exclude_unset=True, exclude={"row_version"})
    if not (data.get("code") or "").strip() or not (data.get("name") or "").strip():
        raise HTTPException(422, "Code and name are required")
    data["code"] = data["code"].strip().upper()
    if db.execute(select(FundingSource).where(FundingSource.engagement_id == eid,
                                              FundingSource.code == data["code"])).scalar():
        raise HTTPException(409, f"Funding source {data['code']} already exists")
    data.setdefault("tag", _guess_tag(data["name"]))
    _validate(db, eid, data)
    s = FundingSource(tenant_id=eng.tenant_id, engagement_id=eid, **data)
    db.add(s)
    db.flush()
    sync_row_codes(db, eid)
    db.flush()
    return to_dict(s)


@router.patch("/funding-sources/{sid}")
def update_source(sid: uuid.UUID, body: SourceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(FundingSource, sid)
    if s is None:
        raise HTTPException(404, "Not found")
    engagement_for(db, user, s.engagement_id, "edit_inputs")
    check_version(s, body.row_version)
    data = body.model_dump(exclude_unset=True, exclude={"row_version", "code"})
    _validate(db, s.engagement_id, data)
    apply(s, data, set(SourceIn.model_fields) - {"row_version", "code"})
    db.flush()
    sync_row_codes(db, s.engagement_id)
    db.flush()
    return to_dict(s)


@router.post("/engagements/{eid}/funding-sources/from-loan-book")
def import_from_loan_book(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create one source per funding label in the latest loan book (by_funding table); existing names are kept."""
    eng = engagement_for(db, user, eid, "edit_inputs")
    ds = db.execute(select(LoanDataset).where(LoanDataset.engagement_id == eid)
                    .order_by(LoanDataset.created_at.desc())).scalars().first()
    if ds is None:
        raise HTTPException(422, "Upload a loan book first (step 6)")
    lines = ((ds.tables or {}).get("by_funding") or [])
    existing = db.execute(select(FundingSource).where(FundingSource.engagement_id == eid)).scalars().all()
    names = {s.name.lower() for s in existing}
    n = len(existing)
    added = 0
    for line in lines:
        label = str(line.get("label") or "").strip()
        if not label or label.lower() in names or label.lower() in ("unknown", "(blank)", "none", "-"):
            continue
        n += 1
        s = FundingSource(tenant_id=eng.tenant_id, engagement_id=eid, code=f"F{n:02d}", name=label,
                          tag=_guess_tag(label), amount=int(line.get("amount") or 0) or None,
                          note=f"From loan book v{ds.version_no}" if getattr(ds, "version_no", None) else "From loan book")
        db.add(s)
        db.flush()
        names.add(label.lower())
        added += 1
    return {"added": added} | _payload(db, eid)
