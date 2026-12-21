"""Background jobs (engine runs, exports). Run by the RQ worker, or inline when no Redis.

Jobs log their audit events as the user who started them (US-2.2).
"""

from __future__ import annotations

import hashlib
import io
import logging
import uuid
from datetime import datetime, timezone

from emt_engine import ENGINE_VERSION, render_text, run_engine, snapshot_hash
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import audit, storage
from .config import get_settings
from .db import SessionLocal
from .models import Engagement, Export, Run, Tenant

log = logging.getLogger("emt.jobs")


def _ctx(ctx: dict) -> audit.AuditContext:
    return audit.AuditContext(
        user_id=uuid.UUID(ctx["user_id"]) if ctx.get("user_id") else None,
        user_email=ctx.get("user_email"),
        role=ctx.get("role"),
        ip=ctx.get("ip"),
        request_id=ctx.get("request_id"),
        reason=ctx.get("reason"),
    )


def ctx_dict(c: audit.AuditContext) -> dict:
    return {"user_id": str(c.user_id) if c.user_id else None, "user_email": c.user_email, "role": c.role,
            "ip": c.ip, "request_id": c.request_id, "reason": c.reason}


def dispatch(func, *args):
    """Queue on Redis when configured, otherwise run inline (dev / single-service)."""
    url = get_settings().redis_url
    if url:
        from redis import Redis
        from rq import Queue

        Queue("emt", connection=Redis.from_url(url)).enqueue(func, *args, job_timeout=600)
        return "queued"
    func(*args)
    return "done"


def execute_run(run_id: str, ctx: dict) -> None:
    db = SessionLocal()
    audit.set_context(db, _ctx(ctx))
    try:
        run = db.get(Run, uuid.UUID(run_id))
        try:
            results = run_engine(run.input_snapshot)
            run.results = results
            run.checks = results["checks"]
            run.result_hash = snapshot_hash(results)
            run.engine_version = ENGINE_VERSION
            run.status = "done"
        except Exception as e:  # noqa: BLE001
            log.exception("engine run failed")
            run.status = "failed"
            run.error = str(e)
        db.commit()
    finally:
        db.close()


# --------------------------------------------------------------------------- client workbook

HEADER = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="1F4E46")


def _sheet(wb, title, headers, rows):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill = HEADER, FILL
    for r in rows:
        ws.append(r)
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, min(60, len(str(h)) + 6))
    ws.freeze_panes = "A2"
    return ws


def build_workbook(eng: Engagement, tenant: Tenant, run: Run, export_id: uuid.UUID, version_no: int,
                   checks: list, user_email: str | None) -> bytes:
    res = run.results or {}
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    cover["A1"] = "ESG Materiality Toolkit: client workbook"
    cover["A1"].font = Font(bold=True, size=16)
    info = [
        ("Bank", tenant.name), ("Engagement", f"{eng.code} - {eng.name}"),
        ("Financial year", eng.financial_year), ("Version", f"v{version_no}"),
        ("Export ID", str(export_id)), ("Run", f"#{run.run_no} ({run.id})"),
        ("Library version", run.library_version_code), ("Engine version", run.engine_version),
        ("Input hash (SHA-256)", run.input_hash), ("Result hash (SHA-256)", run.result_hash),
        ("Exported by", user_email), ("Exported at (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
        ("Quality checks", f"{sum(1 for c in checks if c['severity']=='warning')} warnings, 0 errors"),
        ("Note", "Values only. Every number comes from the run above and can be traced in the toolkit (Lineage)."),
    ]
    for i, (k, v) in enumerate(info, start=3):
        cover.cell(i, 1, k).font = Font(bold=True)
        cover.cell(i, 2, v)
        cover.cell(i, 2).alignment = Alignment(wrap_text=True)
    cover.column_dimensions["A"].width = 26
    cover.column_dimensions["B"].width = 90

    rows = res.get("rows", [])
    _sheet(wb, "Final list", ["Row", "Candidate", "Topic", "Side", "Rating", "Score", "Likelihood (chosen)",
                              "Magnitude", "Horizon", "Material in", "Provisional"],
           [[r["code"], r.get("candidate_code"), r.get("name"), r["side"], r["rating"], r["score"],
             r["likelihood_chosen"], r["magnitude"], r["chosen_horizon"], ", ".join(r["material_in"]),
             "Yes" if r["provisional"] else ""] for r in sorted(rows, key=lambda x: -(x["score"] or 0))])
    _sheet(wb, "Scoring detail", ["Row", "L short", "L medium", "L long", "Magnitude", "Proposed horizon",
                                  "Chosen horizon", "Score", "Rating", "Distance to High"],
           [[r["code"], r["likelihood"]["short"], r["likelihood"]["medium"], r["likelihood"]["long"], r["magnitude"],
             r["proposed_horizon"], r["chosen_horizon"], r["score"], r["rating"], "; ".join(r["distance_to_high"])]
            for r in rows])
    snap = run.input_snapshot or {}
    inputs = {r["id"]: r for r in snap.get("rows", [])}
    _sheet(wb, "Narrative", ["Row", "Topic", "Rating", "Event description", "Rationale"],
           [[r["code"], r.get("name"), r["rating"],
             render_text(inputs.get(r["row_id"], {}).get("event_description"), res, snap, r["row_id"])[0],
             render_text(inputs.get(r["row_id"], {}).get("rationale"), res, snap, r["row_id"])[0]]
            for r in sorted(rows, key=lambda x: -(x["score"] or 0))])
    ws = wb["Narrative"]
    ws.column_dimensions["D"].width = ws.column_dimensions["E"].width = 80
    for row in ws.iter_rows(min_row=2):
        for c in row[3:5]:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    _sheet(wb, "Topic journey", ["Topic", "End status"],
           [[j["code"], j["status"]] for j in res.get("topic_journey", [])])
    _sheet(wb, "Layers", ["Topic", "Name", "Layer 1", "L2 total", "L2 strength", "Verdict", "Peers at 2",
                          "Peers >=1", "Layer 3 outcome", "Final role"],
           [[t["code"], t.get("name"), t.get("l1_result"), t["layer2"]["total"], t["layer2"]["strength"],
             t.get("verdict"), t["peers_at_2"], t["peers_ge_1"], t["outcome"], t["final_role"]]
            for t in res.get("topics", [])])
    f = res.get("funnel", {})
    _sheet(wb, "Funnel", ["Stage", "Count"], [[k.replace("_", " ").capitalize(), v] for k, v in f.items()])
    _sheet(wb, "Quality checks", ["Code", "Severity", "Message", "Accepted"],
           [[c["code"], c["severity"], c["message"], "Yes" if c.get("accepted") else ""] for c in checks])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


EXPORT_KINDS = {
    "client_workbook": ("Materiality", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "word_report": ("Report_draft", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "slide_pack": ("Slides", "pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
}


def create_export(db, eng: Engagement, run: Run, recipient: str | None, checks: list, user_email: str | None,
                  kind: str = "client_workbook") -> Export:
    tenant = db.get(Tenant, eng.tenant_id)
    eng.export_counter = (eng.export_counter or 0) + 1
    version_no = eng.export_counter
    export_id = uuid.uuid4()
    label, ext, mime = EXPORT_KINDS[kind]
    if kind == "client_workbook":
        data = build_workbook(eng, tenant, run, export_id, version_no, checks, user_email)
        from .snapshot import workbook_ratings  # Q08: read the file back before it leaves the toolkit

        want = {r["code"]: r["rating"] for r in (run.results or {}).get("rows", [])}
        if workbook_ratings(data) != want:
            raise RuntimeError("Q08: the client workbook ratings do not match the run; export stopped")
    elif kind == "word_report":
        from .reports import build_word

        data = build_word(db, eng, run, export_id, version_no)
    else:
        from .reports import build_slides

        data = build_slides(db, eng, run, export_id, version_no)
    sha = hashlib.sha256(data).hexdigest()
    filename = f"{tenant.code}_{label}_v{version_no}.{ext}"
    key = f"tenants/{eng.tenant_id}/{eng.id}/exports/{export_id}/{filename}"
    storage.put(db, key, data, mime)
    exp = Export(id=export_id, tenant_id=eng.tenant_id, engagement_id=eng.id, run_id=run.id, version_no=version_no,
                 kind=kind, filename=filename, sha256=sha, size=len(data), recipient=recipient, checks_result=checks,
                 storage_key=key)
    db.add(exp)
    return exp
