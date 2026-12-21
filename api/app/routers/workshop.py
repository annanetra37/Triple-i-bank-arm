"""Validation workshop: the workshop pack (US-13.1) and workshop mode (US-13.3)."""

from __future__ import annotations

import io
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, engagement_for, get_db
from ..models import DECISIONS, Document, Engagement, Run, ScoringRow, TopicAssessment, User
from ..security import role_names
from ..util import to_dict

router = APIRouter(tags=["workshop"])

HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="0B5D4B")
OPEN_STATUSES = ("Requested", "Partially received")


class WorkshopIn(BaseModel):
    on: bool


@router.post("/engagements/{eid}/workshop")
def set_workshop(eid: uuid.UUID, body: WorkshopIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """While workshop mode is on, every change is tagged [workshop] in the audit log, so the set is visible."""
    eng = engagement_for(db, user, eid, "edit_inputs")
    if not role_names(user) & {"lead_reviewer", "admin"}:
        raise HTTPException(403, "Only a lead reviewer starts or ends the workshop")
    if eng.workshop_mode == body.on:
        return to_dict(eng)
    eng.workshop_mode = body.on
    audit.log(db, "workshop_start" if body.on else "workshop_end", eng)
    db.flush()
    return to_dict(eng) | {"message": "Workshop started: every change is now tagged [workshop]." if body.on else
                           "Workshop ended. Run the engine now so the results include the workshop changes."}


def _table(wb, title, headers, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill = HEAD, FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(r)
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = (widths or {}).get(h, max(12, min(50, len(h) + 4)))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    return ws


def build_pack(db: Session, eng: Engagement, run: Run) -> bytes:
    res = run.results or {}
    rows = sorted(res.get("rows", []), key=lambda r: -(r["score"] or 0))
    live = {str(r.id): r for r in db.execute(select(ScoringRow).where(ScoringRow.engagement_id == eng.id)).scalars()}
    th = (run.input_snapshot.get("parameters") or {}).get("thresholds", {})
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    for r in [("Validation workshop pack",), ("Engagement", f"{eng.code} - {eng.name}"),
              ("Run", f"#{run.run_no} ({run.id})"), ("Result hash", run.result_hash),
              ("Ratings", ", ".join(f"{k} {v}" for k, v in (res.get("ratings") or {}).items())),
              ("In this pack", "Final list, matrix, borderline rows with distance to High, open evidence items, "
                               "and the decision sheet for every Medium row."),
              ("After the workshop", "Record each decision in the toolkit: Runs and results → Workshop decisions.")]:
        cover.append(list(r))
    cover["A1"].font = Font(bold=True, size=16)
    cover.column_dimensions["A"].width = 20
    cover.column_dimensions["B"].width = 100

    _table(wb, "Final list", ["Row", "Topic", "Side", "Score", "Rating", "Likelihood", "Magnitude", "Horizon",
                              "Provisional"],
           [[r["code"], r.get("name"), r["side"], r["score"], r["rating"], r["likelihood_chosen"], r["magnitude"],
             r["chosen_horizon"], "yes" if r.get("provisional") else ""] for r in rows], {"Topic": 40})

    ws = _table(wb, "Matrix data", ["Row", "Side", "Likelihood", "Magnitude", "Score", "Rating"],
                [[r["code"], r["side"], r["likelihood_chosen"], r["magnitude"], r["score"], r["rating"]]
                 for r in sorted(rows, key=lambda x: x["side"])])
    chart = ScatterChart()
    chart.title = f"Materiality matrix (High from score {th.get('high_score', 12)}, Medium from {th.get('medium_score', 8)})"
    chart.style = 13
    chart.x_axis.title = "Likelihood"
    chart.y_axis.title = "Magnitude"
    chart.x_axis.scaling.min = chart.y_axis.scaling.min = 1
    chart.x_axis.scaling.max = chart.y_axis.scaling.max = 5
    n_risk = sum(1 for r in rows if r["side"] != "opportunity")
    for label, start, end, symbol, colour in (("Risks", 2, 1 + n_risk, "circle", "B42318"),
                                               ("Opportunities", 2 + n_risk, 1 + len(rows), "diamond", "0B5D4B")):
        if end < start:
            continue
        s = Series(Reference(ws, min_col=4, min_row=start, max_row=end),
                   Reference(ws, min_col=3, min_row=start, max_row=end), title=label)
        s.marker.symbol = symbol
        s.marker.size = 9
        s.marker.graphicalProperties.solidFill = colour
        s.graphicalProperties.line.noFill = True
        chart.series.append(s)
    chart.height, chart.width = 12, 18
    wb.create_sheet("Matrix").add_chart(chart, "B2")

    medium = [r for r in rows if r["rating"] == "Medium"]
    _table(wb, "Borderline rows", ["Row", "Topic", "Score", "Distance to High", "What would make it High"],
           [[r["code"], r.get("name"), r["score"], round(th.get("high_score", 12) - (r["score"] or 0), 2),
             "\n".join(r.get("distance_to_high") or []) or "No single one-step change"] for r in medium],
           {"Topic": 36, "What would make it High": 70})

    docs = db.execute(select(Document).where(Document.engagement_id == eng.id, Document.archived_at.is_(None),
                                             Document.status.in_(OPEN_STATUSES)).order_by(Document.code)).scalars()
    gaps = db.execute(select(TopicAssessment).where(TopicAssessment.engagement_id == eng.id,
                                                    TopicAssessment.evidence_gap_note.is_not(None))).scalars()
    open_rows = [[d.code, d.title, d.status, d.bank_owner, d.due_at.date().isoformat() if d.due_at else "",
                  ", ".join(d.linked_topic_codes or [])] for d in docs]
    open_rows += [[g.code, f"Evidence gap: {g.evidence_gap_note}", "Gap", "", "", g.code] for g in gaps
                  if (g.evidence_gap_note or "").strip()]
    _table(wb, "Open evidence", ["Code", "Item", "Status", "Bank owner", "Due", "Topics"], open_rows, {"Item": 60})

    ws = _table(wb, "Decision sheet", ["Code", "Topic", "Score", "Decision", "Decision maker", "Rationale"],
                [[r["code"], r.get("name"), r["score"], (live.get(r["row_id"]).decision if live.get(r["row_id"]) else None),
                  (live.get(r["row_id"]).decision_maker if live.get(r["row_id"]) else None),
                  (live.get(r["row_id"]).decision_rationale if live.get(r["row_id"]) else None)] for r in medium],
                {"Topic": 36, "Decision": 30, "Decision maker": 20, "Rationale": 60})
    dv = DataValidation(type="list", formula1='"' + ",".join(DECISIONS) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"D2:D{max(2, len(medium) + 1)}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/runs/{run_id}/workshop-pack.xlsx")
def workshop_pack(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if run is None or run.status != "done":
        raise HTTPException(404, "Run not found")
    eng = engagement_for(db, user, run.engagement_id, "edit_inputs")
    data = build_pack(db, eng, run)
    audit.log(db, "download", run, new_value={"file": "workshop pack"})
    return StreamingResponse(io.BytesIO(data),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition":
                                      f'attachment; filename="{eng.code}_Workshop_pack_run{run.run_no}.xlsx"'})
