"""Loan-book upload, column mapping, dataset versions and tables (Epic 6)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, portfolio, storage
from ..deps import current_user, engagement_for, get_db
from ..models import LoanDataset, Tenant, User
from ..util import to_dict

router = APIRouter(tags=["portfolio"])


@router.post("/engagements/{eid}/loanbook/inspect")
async def inspect_file(eid: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    """Read headers and suggest a mapping (saved mapping for this bank first)."""
    eng = engagement_for(db, user, eid, "edit_inputs")
    data = await file.read()
    headers, rows = portfolio.read_rows(file.filename or "", data)
    tenant = db.get(Tenant, eng.tenant_id)
    saved = tenant.loan_mapping or {}
    mapping = {k: v for k, v in saved.items() if v in headers} or portfolio.guess_mapping(headers)
    return {"headers": headers, "row_count": len(rows), "mapping": mapping,
            "template_fields": portfolio.TEMPLATE_FIELDS, "required": sorted(portfolio.REQUIRED),
            "preview": [{k: str(v) for k, v in r.items()} for r in rows[:5]]}


@router.post("/engagements/{eid}/loanbook")
async def upload_loanbook(eid: uuid.UUID, file: UploadFile = File(...), mapping: str = Form(...),
                          as_of: str = Form(...), fs_total_loans: str | None = Form(None),
                          user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    data = await file.read()
    mp = json.loads(mapping)
    headers, rows = portfolio.read_rows(file.filename or "", data)
    fs_total = int(fs_total_loans) if fs_total_loans else (eng.profile or {}).get("total_gross_loans")
    try:
        out = portfolio.process(rows, mp, eng.horizons or {}, date.fromisoformat(as_of),
                                int(fs_total) if fs_total else None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    sha = hashlib.sha256(data).hexdigest()
    n = db.execute(select(func.count()).select_from(LoanDataset).where(LoanDataset.engagement_id == eid)).scalar() + 1
    key = f"tenants/{eng.tenant_id}/{eng.id}/loanbook/v{n}-{sha[:12]}-{file.filename}"
    storage.put(db, key, data, file.content_type)
    ds = LoanDataset(tenant_id=eng.tenant_id, engagement_id=eid, version_no=n, filename=file.filename or "loanbook",
                     sha256=sha, row_count=out["row_count"], total_outstanding=out["total"], mapping=mp,
                     exceptions=out["exceptions"], tables=out["tables"] | {"as_of": as_of}, storage_key=key,
                     fs_total_loans=int(fs_total) if fs_total else None)
    db.add(ds)
    tenant = db.get(Tenant, eng.tenant_id)
    tenant.loan_mapping = mp  # reused next year
    db.flush()
    audit.log(db, "upload", ds, new_value={"sha256": sha, "rows": out["row_count"], "total": out["total"]})
    return to_dict(ds)


@router.get("/engagements/{eid}/loanbook")
def list_datasets(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    rows = db.execute(select(LoanDataset).where(LoanDataset.engagement_id == eid, LoanDataset.archived_at.is_(None))
                      .order_by(LoanDataset.version_no.desc())).scalars().all()
    if rows:
        audit.log(db, "view_sensitive", rows[0])
    return [to_dict(r) for r in rows]


class NoteIn(BaseModel):
    reconciliation_note: str


@router.patch("/loanbook/{dsid}")
def explain(dsid: uuid.UUID, body: NoteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ds = db.get(LoanDataset, dsid)
    engagement_for(db, user, ds.engagement_id, "edit_inputs")
    ds.reconciliation_note = body.reconciliation_note
    db.flush()
    return to_dict(ds)
