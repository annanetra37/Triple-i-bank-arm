"""Generic Excel export and re-import with a diff preview (US-15.1).

Download a table, edit it in Excel, upload it again. The toolkit first shows what would change
(added, changed, archived, problems); nothing is saved until the user confirms. One reason covers
the whole import, and every row change is audited with the import ID (as the request id).
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, engagement_for, get_db
from ..models import (
    FUNDING_TAGS,
    L1_RESULTS,
    SCORE_FIELDS,
    VERDICTS,
    Candidate,
    Document,
    Engagement,
    FundingSource,
    ScoringRow,
    Topic,
    TopicAssessment,
    User,
    ValueChainNode,
    utcnow,
)
from .documents import DOC_STATUSES

router = APIRouter(tags=["excel import"])

MAX_BYTES = 5 * 1024 * 1024
ARCHIVE_HEADER = "Archive (yes to archive)"


@dataclass
class Col:
    field: str
    header: str
    kind: str = "text"  # text / int / bool / choice / score / signal
    choices: list[str] = field(default_factory=list)
    editable: bool = True


@dataclass
class Spec:
    title: str
    model: type
    columns: list[Col]
    can_add: bool = False
    can_archive: bool = False
    note: str = ""


SPECS: dict[str, Spec] = {
    "topics": Spec("Topic assessments (steps 4-5)", TopicAssessment, [
        Col("name", "Topic", editable=False),
        Col("l1_result", "Layer 1 result", "choice", L1_RESULTS),
        Col("l1_rationale", "Layer 1 rationale"),
        *[Col(f"s{i}", f"Signal S{i} (0-2)", "signal") for i in range(1, 6)],
        Col("verdict", "Verdict", "choice", VERDICTS),
        Col("merge_target_code", "Merge into (topic or candidate code)"),
        Col("evidence_gap_note", "Evidence gap note"),
    ], note="One row per universe topic. Codes cannot be added or archived here."),
    "rows": Spec("Scoring rows (step 8)", ScoringRow, [
        Col("candidate", "Candidate", editable=False),
        Col("side", "Side", editable=False),
        *[Col(f, f.replace("_", " ").capitalize() + " (1-5)", "score") for f in SCORE_FIELDS],
        Col("chosen_horizon", "Chosen horizon", "choice", ["short", "medium", "long"]),
        Col("event_description", "Event description"),
        Col("rationale", "Rationale (use placeholders such as {row.score})"),
        Col("provisional", "Provisional (yes/no)", "bool"),
        Col("provisional_reason", "Provisional reason"),
    ], note="Rows come from candidates (step 7), so codes cannot be added or archived here."),
    "documents": Spec("Information requests (step 1)", Document, [
        Col("title", "Title"),
        Col("status", "Status", "choice", DOC_STATUSES),
        Col("priority", "Priority", "choice", ["High", "Medium", "Low"]),
        Col("bank_owner", "Bank owner"),
        Col("purpose", "Purpose"),
        Col("comment", "Comment"),
    ], can_add=True, can_archive=True, note="Add a row with a new code to create a request."),
    "value-chain": Spec("Value-chain map (step 3)", ValueChainNode, [
        Col("stage", "Stage", editable=False),
        Col("name", "Node", editable=False),
        Col("facts", "Facts"),
        Col("applicable", "Applicable (yes/no)", "bool"),
    ]),
    "funding": Spec("Funding sources (steps 2 and 8)", FundingSource, [
        Col("name", "Name"),
        Col("tag", "Tag", "choice", FUNDING_TAGS),
        Col("amount", "Amount (AMD)", "int"),
        Col("note", "Note"),
    ], can_add=True, can_archive=True, note="Allocate sources to opportunity rows on the Loan book page."),
}


def _spec(table: str) -> Spec:
    if table not in SPECS:
        raise HTTPException(404, f"Unknown table. Choose one of: {', '.join(SPECS)}")
    return SPECS[table]


def _objects(db: Session, spec: Spec, eid: uuid.UUID) -> list:
    m = spec.model
    if m is ValueChainNode:
        from .valuechain import ensure_nodes
        ensure_nodes(db, db.get(Engagement, eid))
        db.flush()
    return list(db.execute(select(m).where(m.engagement_id == eid, m.archived_at.is_(None))
                           .order_by(*([m.sort, m.code] if m is ValueChainNode else [m.code]))).scalars())


def _readonly_value(db: Session, obj, col: Col, cache: dict):
    if col.field == "name" and isinstance(obj, TopicAssessment):
        if "topics" not in cache:
            cache["topics"] = {t.id: t.name for t in db.execute(select(Topic)).scalars()}
        return cache["topics"].get(obj.topic_id)
    if col.field == "candidate":
        if "cands" not in cache:
            cache["cands"] = {c.id: f"{c.code} {c.name}" for c in
                              db.execute(select(Candidate).where(Candidate.engagement_id == obj.engagement_id)).scalars()}
        return cache["cands"].get(obj.candidate_id)
    return getattr(obj, col.field, None)


def _cell(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    return v


@router.get("/engagements/{eid}/tables")
def list_tables(eid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    engagement_for(db, user, eid)
    return [{"key": k, "title": s.title, "can_add": s.can_add, "can_archive": s.can_archive, "note": s.note}
            for k, s in SPECS.items()]


@router.get("/engagements/{eid}/tables/{table}.xlsx")
def export_table(eid: uuid.UUID, table: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng = engagement_for(db, user, eid)
    spec = _spec(table)
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    headers = ["Code"] + [c.header + ("" if c.editable else " (read only)") for c in spec.columns]
    if spec.can_archive:
        headers.append(ARCHIVE_HEADER)
    ws.append(headers)
    grey = PatternFill("solid", fgColor="E5E7EB")
    green = PatternFill("solid", fgColor="0B5D4B")
    for i, c in enumerate(ws[1]):
        col = spec.columns[i - 1] if 0 < i <= len(spec.columns) else None
        editable = col is not None and col.editable or c.value == ARCHIVE_HEADER
        c.font = Font(bold=True, color="FFFFFF" if editable else "111827")
        c.fill = green if editable else grey
    cache: dict = {}
    for obj in _objects(db, spec, eid):
        ws.append([obj.code] + [_cell(_readonly_value(db, obj, c, cache)) for c in spec.columns]
                  + ([""] if spec.can_archive else []))
    for i, col in enumerate(spec.columns, start=2):
        letter = ws.cell(1, i).column_letter
        ws.column_dimensions[letter].width = 50 if col.kind == "text" and col.editable else 18
        if col.kind in ("choice", "bool") and col.editable:
            opts = col.choices if col.kind == "choice" else ["yes", "no"]
            dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}2000")
    ws.column_dimensions["A"].width = 12
    ws.freeze_panes = "B2"
    about = wb.create_sheet("About")
    for r in [("ESG Materiality Toolkit: editable table",), ("Table", table), ("Title", spec.title),
              ("Engagement", f"{eng.code} - {eng.name}"),
              ("Exported (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
              ("How to use", "Edit the green columns, keep the Code column as it is, then upload this file on the "
                             "Import page. You will see every change before anything is saved."),
              ("Note", spec.note or "-")]:
        about.append(list(r))
    about["A1"].font = Font(bold=True, size=14)
    about.column_dimensions["A"].width = 18
    about.column_dimensions["B"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    audit.log(db, "download", None, engagement_id=eid, tenant_id=eng.tenant_id, object_type="table",
              object_code=table)
    return StreamingResponse(io.BytesIO(buf.getvalue()),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{eng.code}_{table}.xlsx"'})


def _norm(col: Col, v):
    """Turn a cell into the stored value, or raise ValueError with a plain message."""
    if isinstance(v, str):
        v = v.strip()
    if v in (None, ""):
        if col.kind == "signal":
            return 0
        if col.kind == "bool":
            return False
        return None
    if col.kind in ("score", "signal", "int"):
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"'{v}' is not a number") from None
        if f != int(f):
            raise ValueError(f"'{v}' must be a whole number")
        n = int(f)
        if col.kind == "score" and n not in (1, 2, 3, 4, 5):
            raise ValueError(f"{n} must be 1-5 or blank")
        if col.kind == "signal" and n not in (0, 1, 2):
            raise ValueError(f"{n} must be 0, 1 or 2")
        return n
    if col.kind == "bool":
        s = str(v).lower()
        if s in ("yes", "y", "true", "1", "x"):
            return True
        if s in ("no", "n", "false", "0"):
            return False
        raise ValueError(f"'{v}' must be yes or no")
    if col.kind == "choice":
        for c in col.choices:
            if str(v).lower() == c.lower():
                return c
        raise ValueError(f"'{v}' must be one of: {', '.join(col.choices)}")
    return str(v)


def _current(obj, col: Col):
    v = getattr(obj, col.field, None)
    if col.kind == "text" and v == "":
        return None
    return v


def _diff(db: Session, spec: Spec, eid: uuid.UUID, data: bytes) -> dict:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(422, "This is not an Excel file (.xlsx) the toolkit can read") from None
    ws = wb["Data"] if "Data" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise HTTPException(422, "The sheet is empty")
    head = [str(h or "").replace(" (read only)", "").strip() for h in rows[0]]
    if not head or head[0].lower() != "code":
        raise HTTPException(422, "The first column must be Code. Download the table again and edit that file.")
    by_header = {c.header.lower(): c for c in spec.columns if c.editable}
    idx = {i: by_header[h.lower()] for i, h in enumerate(head) if h.lower() in by_header}
    arch_i = next((i for i, h in enumerate(head) if h == ARCHIVE_HEADER), None)
    if not idx and arch_i is None:
        raise HTTPException(422, "No editable columns found. Download the table again and edit that file.")
    existing = {o.code.upper(): o for o in _objects(db, spec, eid)}
    added, changed, archived, problems, seen = [], [], [], [], set()
    for n, r in enumerate(rows[1:], start=2):
        if r is None or all(v in (None, "") for v in r):
            continue
        code = str(r[0] or "").strip().upper()
        if not code:
            problems.append({"line": n, "code": None, "message": "Code is empty"})
            continue
        if code in seen:
            problems.append({"line": n, "code": code, "message": "This code appears more than once"})
            continue
        seen.add(code)
        values, bad = {}, False
        for i, col in idx.items():
            try:
                values[col.field] = _norm(col, r[i] if i < len(r) else None)
            except ValueError as e:
                problems.append({"line": n, "code": code, "message": f"{col.header}: {e}"})
                bad = True
        if bad:
            continue
        wants_archive = arch_i is not None and arch_i < len(r) and str(r[arch_i] or "").strip().lower() in ("yes", "y", "x")
        obj = existing.get(code)
        if obj is None:
            if not spec.can_add:
                problems.append({"line": n, "code": code, "message": "Unknown code; rows cannot be added to this table"})
            elif not wants_archive:
                if any(f in values and not values[f] for f in ("title", "name") if f in {c.field for c in spec.columns}):
                    problems.append({"line": n, "code": code, "message": "A new row needs a title or name"})
                else:
                    added.append({"line": n, "code": code, "values": values})
            continue
        if wants_archive:
            archived.append({"line": n, "code": code})
            continue
        fields = [{"field": f, "header": next(c.header for c in spec.columns if c.field == f),
                   "old": _current(obj, next(c for c in spec.columns if c.field == f)), "new": v}
                  for f, v in values.items() if _current(obj, next(c for c in spec.columns if c.field == f)) != v]
        if fields:
            changed.append({"line": n, "code": code, "id": str(obj.id), "fields": fields})
    return {"added": added, "changed": changed, "archived": archived, "problems": problems,
            "unchanged": len(existing) - len(changed) - len(archived) - sum(1 for c in existing if c not in seen),
            "not_in_file": sorted(c for c in existing if c not in seen)}


@router.post("/engagements/{eid}/tables/{table}/import")
async def import_table(eid: uuid.UUID, table: str, file: UploadFile = File(...), commit: bool = Form(False),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    eng: Engagement = engagement_for(db, user, eid, "edit_inputs")
    spec = _spec(table)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 5 MB")
    diff = _diff(db, spec, eid, data)
    total = len(diff["added"]) + len(diff["changed"]) + len(diff["archived"])
    if not commit:
        return diff | {"committed": False, "total_changes": total}
    if diff["problems"]:
        raise HTTPException(422, "Fix the problems listed in the preview first, then upload again")
    if total == 0:
        return diff | {"committed": False, "total_changes": 0}
    ctx = audit.get_context(db)
    if not (ctx.reason or "").strip():
        raise HTTPException(422, {"reason_required": ["import"],
                                  "message": "Give one reason for this import; it is recorded on every change."})
    import_id = uuid.uuid4()
    ctx.request_id = f"import-{import_id}"
    objs = {str(o.id): o for o in _objects(db, spec, eid)}
    by_code = {o.code.upper(): o for o in objs.values()}
    for ch in diff["changed"]:
        o = objs[ch["id"]]
        for f in ch["fields"]:
            setattr(o, f["field"], f["new"])
    for a in diff["added"]:
        db.add(spec.model(tenant_id=eng.tenant_id, engagement_id=eid, code=a["code"],
                          **{k: v for k, v in a["values"].items() if v is not None}))
    for a in diff["archived"]:
        by_code[a["code"]].archived_at = utcnow()
    db.flush()
    if spec.model is FundingSource:
        from .funding import sync_row_codes
        sync_row_codes(db, eid)
    if spec.model is TopicAssessment:
        from .valuechain import sync_subtopics
        sync_subtopics(db, eid)
    audit.log(db, "import", None, engagement_id=eid, tenant_id=eng.tenant_id, object_type="table",
              object_id=str(import_id), object_code=table,
              new_value={"file": file.filename, "added": len(diff["added"]), "changed": len(diff["changed"]),
                         "archived": len(diff["archived"])})
    db.flush()
    return diff | {"committed": True, "import_id": str(import_id), "total_changes": total}
