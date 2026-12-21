"""Unified document register, uploads with versions, citations, request export (Epic 5)."""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, clamav, mailer, storage
from ..deps import current_user, engagement_for, get_db, require
from ..models import Citation, Document, DocumentVersion, Engagement, EngagementMember, LoanDataset, User, utcnow
from ..security import bank_tenants, is_bank_user, role_names
from ..util import apply, check_version, to_dict

router = APIRouter(tags=["documents"])

DOC_STATUSES = ["Not requested", "Requested", "Received", "Partially received", "Not available"]
PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}
MAX_UPLOAD = 50 * 1024 * 1024


def _doc_payload(db: Session, d: Document, cite_counts: dict) -> dict:
    return to_dict(d) | {
        "versions": [to_dict(v) for v in d.versions],
        "times_cited": cite_counts.get(d.id, 0),
    }


def _cite_counts(db: Session, eid: uuid.UUID) -> dict:
    return dict(db.execute(
        select(DocumentVersion.document_id, func.count(Citation.id))
        .join(Citation, Citation.document_version_id == DocumentVersion.id)
        .where(Citation.engagement_id == eid, Citation.archived_at.is_(None))
        .group_by(DocumentVersion.document_id)
    ).all())


@router.get("/engagements/{eid}/documents")
def list_documents(eid: uuid.UUID, view: str = "all", user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    docs = db.execute(select(Document).where(Document.engagement_id == eid, Document.archived_at.is_(None))
                      .order_by(Document.code)).scalars().all()
    counts = _cite_counts(db, eid)
    if view == "open":
        docs = [d for d in docs if d.status in ("Requested", "Partially received")]
        docs.sort(key=lambda d: (PRIORITY_ORDER.get(d.priority, 9), d.code))
    elif view == "evidence":
        docs = [d for d in docs if counts.get(d.id)]
    return [_doc_payload(db, d, counts) for d in docs]


class DocIn(BaseModel):
    title: str | None = None
    status: str | None = None
    readability: str | None = None
    priority: str | None = None
    bank_owner: str | None = None
    purpose: str | None = None
    request_code: str | None = None
    due_at: datetime | None = None
    comment: str | None = None
    linked_topic_codes: list[str] | None = None
    row_version: int | None = None


@router.post("/engagements/{eid}/documents")
def create_document(eid: uuid.UUID, body: DocIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    n = db.execute(select(func.count()).select_from(Document).where(Document.engagement_id == eid)).scalar() + 1
    d = Document(tenant_id=eng.tenant_id, engagement_id=eid, code=f"D{n:02d}", title=body.title or "Untitled",
                 status=body.status or "Not requested", priority=body.priority or "Medium",
                 bank_owner=body.bank_owner, purpose=body.purpose, request_code=body.request_code,
                 due_at=body.due_at, linked_topic_codes=body.linked_topic_codes or [])
    db.add(d)
    db.flush()
    return _doc_payload(db, d, {})


@router.patch("/documents/{did}")
def update_document(did: uuid.UUID, body: DocIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if d is None:
        raise HTTPException(404, "Document not found")
    eng = engagement_for(db, user, d.engagement_id)
    check_version(d, body.row_version)
    data = body.model_dump(exclude_unset=True)
    if eng.tenant_id in bank_tenants(user) and not (role_names(user) & {"consultant", "lead_reviewer"}):
        # bank portal: coordinators may only update status (e.g. Not available) and comment
        require(db, user, "upload_documents", eng.tenant_id)
        allowed = {"status", "comment"}
        if data.get("status") not in (None, "Not available", "Partially received", "Received"):
            raise HTTPException(403, "Bank users can mark items Received, Partially received or Not available")
    else:
        require(db, user, "edit_inputs", eng.tenant_id)
        allowed = set(DocIn.model_fields) - {"row_version"}
    if "status" in data:
        if data["status"] not in DOC_STATUSES:
            raise HTTPException(422, "Unknown status")
        if data["status"] == "Requested" and not d.requested_at:
            d.requested_at = utcnow()
        if data["status"] in ("Received", "Partially received") and not d.received_at:
            d.received_at = utcnow()
    apply(d, data, allowed)
    db.flush()
    return _doc_payload(db, d, _cite_counts(db, d.engagement_id))


@router.delete("/documents/{did}")
def archive_document(did: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, did)
    engagement_for(db, user, d.engagement_id, "edit_inputs")
    reason = (audit.get_context(db).reason or "").strip()
    if not reason:
        raise HTTPException(422, {"reason_required": ["archived_at"], "message": "Archiving needs a reason"})
    d.archived_at, d.archived_by, d.archive_reason = utcnow(), user.id, reason
    return {"ok": True}


def _store_version(db: Session, user: User, eng: Engagement, d: Document, data: bytes, filename: str,
                   content_type: str | None, key: str | None = None, vid: uuid.UUID | None = None) -> DocumentVersion:
    """Hash, virus-scan and record a new version. The file is downloadable only if clean or not scanned."""
    sha = hashlib.sha256(data).hexdigest()
    no = (max([v.version_no for v in d.versions], default=0)) + 1
    vid = vid or uuid.uuid4()
    if key is None:
        key = f"tenants/{eng.tenant_id}/{eng.id}/documents/{d.id}/v{no}-{vid}"
        storage.put(db, key, data, content_type)
    status, detail = clamav.scan(data)
    v = DocumentVersion(id=vid, tenant_id=eng.tenant_id, engagement_id=eng.id, document_id=d.id, version_no=no,
                        filename=filename or "file", content_type=content_type, size=len(data),
                        sha256=sha, storage_key=key, scan_status=status, scan_detail=detail,
                        scanned_at=utcnow() if status != "not_scanned" else None)
    db.add(v)
    if status in ("clean", "not_scanned") and d.status in ("Not requested", "Requested"):
        d.status = "Received"
        d.received_at = d.received_at or utcnow()
    db.flush()
    audit.log(db, "upload", v, new_value={"sha256": sha, "size": len(data), "version_no": no, "scan": status})
    if status == "infected":
        audit.log(db, "virus_found", v, new_value={"detail": detail})
    if is_bank_user(user):
        _notify_team(db, eng, d, v, user)
    return v


def _notify_team(db: Session, eng: Engagement, d: Document, v: DocumentVersion, user: User) -> None:
    """US-5.5: tell the consultant team when the bank uploads."""
    emails = db.execute(select(User.email).join(EngagementMember, EngagementMember.user_id == User.id).where(
        EngagementMember.engagement_id == eng.id, EngagementMember.archived_at.is_(None),
        User.archived_at.is_(None))).scalars().all()
    if not emails:
        return
    link = mailer.app_link(f"/e/{eng.id}/documents")
    mailer.send(list(emails), f"[{eng.code}] {user.name} uploaded {d.code} {d.title}",
                f"{user.name} ({user.email}) uploaded a new file to {d.code} {d.title}:\n\n"
                f"  {v.filename} (version {v.version_no}, {v.size:,} bytes, scan: {v.scan_status})\n\n"
                f"Open the document register: {link}\n")


def _doc_for_upload(db: Session, user: User, did: uuid.UUID) -> tuple[Document, Engagement]:
    d = db.get(Document, did)
    if d is None:
        raise HTTPException(404, "Document not found")
    eng = engagement_for(db, user, d.engagement_id)
    require(db, user, "upload_documents", eng.tenant_id)
    return d, eng


@router.post("/documents/{did}/upload")
async def upload(did: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    d, eng = _doc_for_upload(db, user, did)
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File larger than 50 MB")
    v = _store_version(db, user, eng, d, data, file.filename or "file", file.content_type)
    return to_dict(v)


# Direct upload to the bucket with a signed URL (US-0.3). Used by the app when S3_DIRECT_UPLOAD is on.
class UploadUrlIn(BaseModel):
    filename: str
    content_type: str | None = None
    size: int


class UploadDoneIn(BaseModel):
    key: str
    filename: str
    content_type: str | None = None


@router.get("/storage/info")
def storage_info(user: User = Depends(current_user)):
    return {"direct_upload": storage.direct_upload(), "virus_scan": clamav.enabled(), "max_mb": MAX_UPLOAD // (1024 * 1024)}


@router.post("/documents/{did}/upload-url")
def upload_url(did: uuid.UUID, body: UploadUrlIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d, eng = _doc_for_upload(db, user, did)
    if not storage.direct_upload():
        raise HTTPException(409, "Direct upload is off: send the file to /documents/{id}/upload")
    if body.size > MAX_UPLOAD:
        raise HTTPException(413, "File larger than 50 MB")
    key = f"tenants/{eng.tenant_id}/{eng.id}/documents/{d.id}/incoming-{uuid.uuid4()}"
    return {"key": key, "url": storage.signed_put_url(key, body.content_type)}


@router.post("/documents/{did}/upload-complete")
def upload_complete(did: uuid.UUID, body: UploadDoneIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d, eng = _doc_for_upload(db, user, did)
    prefix = f"tenants/{eng.tenant_id}/{eng.id}/documents/{d.id}/incoming-"
    if not body.key.startswith(prefix):
        raise HTTPException(400, "This upload key does not belong to this document")
    try:
        data = storage.get(db, body.key)
    except Exception:
        raise HTTPException(400, "The file did not arrive in storage. Try the upload again.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File larger than 50 MB")
    v = _store_version(db, user, eng, d, data, body.filename, body.content_type, key=body.key)
    return to_dict(v)


@router.post("/document-versions/{vid}/rescan")
def rescan(vid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = db.get(DocumentVersion, vid)
    if v is None:
        raise HTTPException(404, "Not found")
    eng = engagement_for(db, user, v.engagement_id)
    require(db, user, "upload_documents", eng.tenant_id)
    status, detail = clamav.scan(storage.get(db, v.storage_key))
    v.scan_status, v.scan_detail, v.scanned_at = status, detail, utcnow()
    audit.log(db, "virus_scan", v, new_value={"scan": status, "detail": detail})
    if status == "infected":
        audit.log(db, "virus_found", v, new_value={"detail": detail})
    return to_dict(v)


@router.get("/document-versions/{vid}/download")
def download(vid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = db.get(DocumentVersion, vid)
    if v is None:
        raise HTTPException(404, "Not found")
    engagement_for(db, user, v.engagement_id)
    if v.scan_status == "infected":
        raise HTTPException(423, f"Blocked: the virus scan found {v.scan_detail or 'a threat'} in this file.")
    if v.scan_status == "scan_failed":
        raise HTTPException(423, "Not available yet: the virus scan could not run. Use Rescan, or ask an admin.")
    audit.log(db, "download", v)
    url = storage.signed_url(v.storage_key, v.filename)
    if url:
        return {"url": url}
    data = storage.get(db, v.storage_key)
    return StreamingResponse(io.BytesIO(data), media_type=v.content_type or "application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{v.filename}"'})


@router.get("/engagements/{eid}/requests.xlsx")
def export_requests(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    docs = db.execute(select(Document).where(Document.engagement_id == eid, Document.archived_at.is_(None),
                      Document.status.in_(["Not requested", "Requested", "Partially received"]))).scalars().all()
    docs.sort(key=lambda d: (PRIORITY_ORDER.get(d.priority, 9), d.code))
    wb = Workbook()
    ws = wb.active
    ws.title = "Open requests"
    ws.append(["Code", "Request", "Title", "Priority", "Owner", "Purpose", "Status", "Due"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for d in docs:
        ws.append([d.code, d.request_code, d.title, d.priority, d.bank_owner, d.purpose, d.status,
                   d.due_at.date().isoformat() if d.due_at else ""])
    for col, w in zip("ABCDEFGH", [8, 10, 50, 10, 24, 60, 18, 12]):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    audit.log(db, "export", eng, new_value={"kind": "request_list", "items": len(docs)})
    return StreamingResponse(io.BytesIO(buf.getvalue()),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{eng.code}_requests.xlsx"'})


# --------------------------------------------------------------------------- citations


class CitationIn(BaseModel):
    object_type: str
    object_id: uuid.UUID
    field: str
    # a document version + page ...
    document_version_id: uuid.UUID | None = None
    page: str | None = None
    quote: str | None = None
    # ... or a loan-book dataset cell (US-6.9)
    loan_dataset_id: uuid.UUID | None = None
    dataset_table: str | None = None
    dataset_cell: str | None = None


def dataset_cell_value(ds: LoanDataset, table: str, cell: str):
    """Resolve 'Label · column' (or a scalar table such as top10_share) in a dataset's tables."""
    t = (ds.tables or {}).get(table)
    if t is None:
        return None
    if not isinstance(t, list):
        return t if cell in ("value", "") else None
    label, _, col = cell.partition(" · ")
    row = next((r for r in t if str(r.get("label")) == label), None)
    return None if row is None else row.get(col or "share")


def citation_payload(db: Session, c: Citation) -> dict:
    if c.loan_dataset_id:
        ds = db.get(LoanDataset, c.loan_dataset_id)
        latest = db.execute(select(func.max(LoanDataset.version_no)).where(
            LoanDataset.engagement_id == c.engagement_id, LoanDataset.archived_at.is_(None))).scalar() or 0
        return to_dict(c) | {"kind": "dataset", "document_code": f"Loan book v{ds.version_no}",
                             "document_title": f"{c.dataset_table} · {c.dataset_cell}", "version_no": ds.version_no,
                             "newer_version_available": latest > ds.version_no, "filename": ds.filename,
                             "sha256": ds.sha256, "value": dataset_cell_value(ds, c.dataset_table or "", c.dataset_cell or "")}
    v = db.get(DocumentVersion, c.document_version_id)
    d = db.get(Document, v.document_id)
    latest = max(x.version_no for x in d.versions)
    return to_dict(c) | {"kind": "document", "document_code": d.code, "document_title": d.title, "version_no": v.version_no,
                         "newer_version_available": latest > v.version_no, "filename": v.filename, "sha256": v.sha256}


_citation_payload = citation_payload


@router.get("/engagements/{eid}/citations")
def list_citations(eid: uuid.UUID, object_id: uuid.UUID | None = None, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    q = select(Citation).where(Citation.engagement_id == eid, Citation.archived_at.is_(None))
    if object_id:
        q = q.where(Citation.object_id == object_id)
    return [_citation_payload(db, c) for c in db.execute(q).scalars()]


@router.post("/engagements/{eid}/citations")
def add_citation(eid: uuid.UUID, body: CitationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid, "edit_inputs")
    data = body.model_dump()
    if body.loan_dataset_id:
        ds = db.get(LoanDataset, body.loan_dataset_id)
        if ds is None or ds.engagement_id != eid:
            raise HTTPException(422, "Pick a loan-book version from this engagement")
        if not body.dataset_table or not body.dataset_cell:
            raise HTTPException(422, "A loan-book citation needs a table and a cell")
        if dataset_cell_value(ds, body.dataset_table, body.dataset_cell) is None:
            raise HTTPException(422, f"No cell '{body.dataset_cell}' in table {body.dataset_table} of loan book v{ds.version_no}")
        data["document_version_id"] = None
    else:
        v = db.get(DocumentVersion, body.document_version_id) if body.document_version_id else None
        if v is None or v.engagement_id != eid:
            raise HTTPException(422, "Pick a document version from this engagement")
    c = Citation(tenant_id=eng.tenant_id, engagement_id=eid, **data)
    db.add(c)
    db.flush()
    return citation_payload(db, c)


@router.get("/engagements/{eid}/dataset-cells")
def dataset_cells(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The citable cells of the latest loan-book version (for the citation picker)."""
    engagement_for(db, user, eid)
    ds = db.execute(select(LoanDataset).where(LoanDataset.engagement_id == eid, LoanDataset.archived_at.is_(None))
                    .order_by(LoanDataset.version_no.desc()).limit(1)).scalar_one_or_none()
    if ds is None:
        return {"dataset": None, "tables": {}}
    tables: dict[str, list[dict]] = {}
    for name, t in (ds.tables or {}).items():
        if isinstance(t, list):
            cells = []
            for r in t:
                for col in ("share", "amount"):
                    if col in r:
                        cells.append({"cell": f"{r.get('label')} · {col}", "value": r[col]})
            tables[name] = cells
        elif isinstance(t, (int, float)):
            tables[name] = [{"cell": "value", "value": t}]
    return {"dataset": {"id": str(ds.id), "version_no": ds.version_no, "filename": ds.filename}, "tables": tables}


@router.delete("/citations/{cid}")
def archive_citation(cid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Citation, cid)
    engagement_for(db, user, c.engagement_id, "edit_inputs")
    c.archived_at, c.archived_by = utcnow(), user.id
    c.archive_reason = audit.get_context(db).reason or "Removed"
    return {"ok": True}




@router.post("/engagements/{eid}/reminders")
def send_reminders(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Send overdue-request reminders to the bank now (US-5.8); the nightly job does it automatically."""
    from .. import reminders

    eng = engagement_for(db, user, eid, "edit_inputs")
    r = reminders.send_for_engagement(db, eng, force=True)
    return r | {"email_enabled": mailer.email_enabled()}
