"""Word report skeleton (US-15.6) and slide pack (US-15.7), filled from a run.

Every number comes from the run; anything the toolkit cannot fill is marked as a gap, so drafting
starts early without inventing content.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Document, Engagement, Requirement, Run, ScoringRow, Tenant, TopicAssessment

LOGO = Path(__file__).parent / "assets" / "triple-i-logo.png"
GREEN = (0x00, 0x37, 0x00)
GREEN_2 = (0x1D, 0x6B, 0x2C)
RED = (0xB4, 0x23, 0x18)
AMBER = (0xA8, 0x48, 0x0A)
PILLARS = ["Governance", "Strategy", "Risk management", "Metrics and targets"]
OPEN = ("Requested", "Partially received")


def report_scope(db: Session, eng: Engagement, run: Run) -> dict:
    """Which rows are reported, which are described under risk management, which are excluded."""
    res = run.results or {}
    rows = sorted(res.get("rows", []), key=lambda r: -(r["score"] or 0))
    live = {str(r.id): r for r in db.execute(select(ScoringRow).where(ScoringRow.engagement_id == eng.id)).scalars()}
    report, risk_mgmt, excluded, undecided = [], [], [], []
    for r in rows:
        d = live.get(r["row_id"]).decision if live.get(r["row_id"]) else None
        if r["rating"] == "High" or (r["rating"] == "Medium" and d == "Report"):
            report.append(r)
        elif r["rating"] == "Medium" and d == "Describe under risk management":
            risk_mgmt.append(r)
        elif r["rating"] == "Medium" and not d:
            undecided.append(r)
        else:
            excluded.append(r | {"decision": d})
    inputs = {x["id"]: x for x in run.input_snapshot.get("rows", [])}
    docs = db.execute(select(Document).where(Document.engagement_id == eng.id, Document.archived_at.is_(None))).scalars().all()
    open_docs = [d for d in docs if d.status in OPEN]
    gaps = {a.code: a.evidence_gap_note for a in db.execute(select(TopicAssessment).where(
        TopicAssessment.engagement_id == eng.id, TopicAssessment.evidence_gap_note.is_not(None))).scalars()
        if (a.evidence_gap_note or "").strip()}
    lib_reqs: dict[str, list[str]] = {}
    topics = {t["topic_id"]: t for t in run.input_snapshot.get("topics", [])}
    for q in db.execute(select(Requirement).where(Requirement.topic_id.in_([__import__("uuid").UUID(t) for t in topics]))
                        ).scalars() if topics else []:
        lib_reqs.setdefault(str(q.topic_id), []).append(f"{q.standard} {q.paragraph}")
    cand_topics: dict[str, list[dict]] = {}
    for t in run.input_snapshot.get("topics", []):
        if t.get("candidate_id"):
            cand_topics.setdefault(t["candidate_id"], []).append(t)
    return {"rows": rows, "report": report, "risk_mgmt": risk_mgmt, "excluded": excluded, "undecided": undecided,
            "inputs": inputs, "open_docs": open_docs, "gaps": gaps, "requirements": lib_reqs,
            "cand_topics": cand_topics, "ratings": res.get("ratings") or {}, "funnel": res.get("funnel") or {}}


def _row_topics(scope: dict, run: Run, row: dict) -> list[dict]:
    cand_id = next((c["id"] for c in run.input_snapshot.get("candidates", []) if c["code"] == row.get("candidate_code")), None)
    return sorted(scope["cand_topics"].get(cand_id, []), key=lambda t: (not t.get("is_lead"), t["code"]))


# --------------------------------------------------------------------------- Word


def build_word(db: Session, eng: Engagement, run: Run, export_id, version_no: int) -> bytes:
    from docx import Document as Docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    tenant = db.get(Tenant, eng.tenant_id)
    sc = report_scope(db, eng, run)
    doc = Docx()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    for name, size in (("Title", 26), ("Heading 1", 18), ("Heading 2", 14), ("Heading 3", 12)):
        doc.styles[name].font.color.rgb = RGBColor(*GREEN)
        doc.styles[name].font.size = Pt(size)

    def gap(p, text):
        r = p.add_run(f"[GAP: {text}]")
        r.bold = True
        r.font.color.rgb = RGBColor(*RED)

    def fill(p, text):
        r = p.add_run(text)
        r.font.color.rgb = RGBColor(*GREEN_2)

    if LOGO.exists():
        doc.add_picture(str(LOGO), width=Cm(4.5))
    t = doc.add_heading(f"{tenant.name}: sustainability-related financial disclosures", 0)
    t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for r in t.runs:
        r.font.color.rgb = RGBColor(*GREEN)
    doc.add_paragraph(f"Draft report skeleton · {eng.code} · financial year {eng.financial_year} · version v{version_no}")
    p = doc.add_paragraph()
    p.add_run("How to use this draft. ").bold = True
    p.add_run("Green text is filled from engine run #{} and must not be retyped. Red [GAP] marks show what is still "
              "missing. Write the narrative around them; regenerate the draft after each new run.".format(run.run_no))
    p = doc.add_paragraph()
    p.add_run("Basis of preparation. ").bold = True
    p.add_run("This report has been prepared with reference to IFRS S1 General Requirements for Disclosure of "
              "Sustainability-related Financial Information and IFRS S2 Climate-related Disclosures. ")
    gap(p, "first-year reliefs used (e.g. comparatives, Scope 3, climate-first): confirm with the bank")

    doc.add_heading("Material topics at a glance", 1)
    tbl = doc.add_table(rows=1, cols=5)
    tbl.style = "Light Grid Accent 1"
    for i, h in enumerate(["Row", "Topic", "Score", "Rating", "Horizon"]):
        tbl.rows[0].cells[i].text = h
    for r in sc["report"]:
        c = tbl.add_row().cells
        c[0].text, c[1].text = r["code"], r.get("name") or ""
        c[2].text, c[3].text, c[4].text = f"{r['score']:.2f}", r["rating"], r.get("chosen_horizon") or ""
    if not sc["report"]:
        gap(doc.add_paragraph(), "no row is rated High or decided Report yet")
    if sc["undecided"]:
        gap(doc.add_paragraph(), "Medium rows without a workshop decision: " + ", ".join(r["code"] for r in sc["undecided"]))

    for pillar in PILLARS:
        doc.add_heading(pillar, 1)
        if pillar == "Governance":
            p = doc.add_paragraph("Board and management oversight of sustainability-related risks and opportunities. ")
            gap(p, "governance body, its terms of reference, frequency of updates, skills and remuneration link")
        if pillar == "Risk management":
            p = doc.add_paragraph("How the bank identified, assessed and prioritised these topics: a four-layer "
                                  "screening of ")
            fill(p, f"{sc['funnel'].get('universe', '–')} topics")
            p.add_run(", then scoring of ")
            fill(p, f"{sc['funnel'].get('rows', '–')} risk and opportunity rows")
            p.add_run(" on likelihood and magnitude, with ratings ")
            fill(p, ", ".join(f"{k} {v}" for k, v in sc["ratings"].items()))
            p.add_run(".")
            for r in sc["risk_mgmt"]:
                q = doc.add_paragraph(style="List Bullet")
                fill(q, f"{r['code']} {r.get('name')} (Medium, score {r['score']:.2f})")
                q.add_run(": described here, as decided in the validation workshop. ")
                gap(q, "how this risk is monitored and managed")
        for r in sc["report"]:
            doc.add_heading(f"{r.get('name')} ({r['code']})", 2)
            topics = _row_topics(sc, run, r)
            inp = sc["inputs"].get(r["row_id"], {})
            if pillar == "Strategy":
                p = doc.add_paragraph()
                p.add_run("Rating: ")
                fill(p, f"{r['rating']} (score {r['score']:.2f}; likelihood {r['likelihood_chosen']:.2f}, "
                        f"magnitude {r['magnitude']:.2f}; {r['side']}; {r.get('chosen_horizon')}-term horizon)")
                p = doc.add_paragraph()
                p.add_run("Event: ")
                if (inp.get("event_description") or "").strip():
                    from emt_engine import render_text
                    fill(p, render_text(inp["event_description"], run.results or {}, run.input_snapshot, r["row_id"])[0])
                else:
                    gap(p, "event description")
                p = doc.add_paragraph()
                p.add_run("Effects on the business model, strategy and financial position: ")
                gap(p, "current and anticipated effects; resilience and scenario analysis")
            elif pillar == "Governance":
                gap(doc.add_paragraph(), f"who oversees {r.get('name')} and how often they are briefed")
            elif pillar == "Risk management":
                p = doc.add_paragraph("Included in the bank's overall risk management: ")
                gap(p, "process, owners and integration with credit risk")
            else:
                reqs = sorted({x for t in topics for x in sc["requirements"].get(t["topic_id"], [])})
                p = doc.add_paragraph("Disclosure requirements: ")
                if reqs:
                    fill(p, "; ".join(reqs))
                else:
                    gap(p, "requirements mapping for this topic")
                p = doc.add_paragraph("Metrics and targets: ")
                gap(p, "metrics, baseline, targets and progress")
                codes = {t["code"] for t in topics}
                open_items = [d for d in sc["open_docs"] if codes & set(d.linked_topic_codes or [])]
                gap_notes = [f"{c}: {sc['gaps'][c]}" for c in sorted(codes) if c in sc["gaps"]]
                if open_items or gap_notes or inp.get("open_requests") or r.get("provisional"):
                    p = doc.add_paragraph("Evidence still open: ")
                    gap(p, "; ".join([f"{d.code} {d.title}" for d in open_items] + gap_notes
                                     + (["row is provisional"] if r.get("provisional") else [])))

    doc.add_heading("Appendix: lineage references", 1)
    for k, v in [("Engine run", f"#{run.run_no} ({run.id})"), ("Library version", run.library_version_code),
                 ("Engine version", run.engine_version), ("Input hash", run.input_hash), ("Result hash", run.result_hash),
                 ("Export ID", str(export_id)),
                 ("Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))]:
        p = doc.add_paragraph()
        p.add_run(f"{k}: ").bold = True
        p.add_run(str(v))
    doc.add_paragraph("Each number above can be traced in the toolkit: Runs and results → the run → click the row.")
    if sc["excluded"]:
        doc.add_heading("Rows not reported", 2)
        for r in sc["excluded"]:
            doc.add_paragraph(f"{r['code']} {r.get('name')}: {r.get('rating') or 'not scored'}"
                              + (f", decided '{r['decision']}'" if r.get("decision") else ""), style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- slides


def build_slides(db: Session, eng: Engagement, run: Run, export_id, version_no: int) -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE
    from pptx.util import Emu, Inches, Pt

    tenant = db.get(Tenant, eng.tenant_id)
    sc = report_scope(db, eng, run)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    th = (run.input_snapshot.get("parameters") or {}).get("thresholds", {})

    def title(slide, text, sub=None):
        tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(12), Inches(0.9)).text_frame
        tb.word_wrap = True
        tb.text = text
        tb.paragraphs[0].runs[0].font.size = Pt(30)
        tb.paragraphs[0].runs[0].font.bold = True
        tb.paragraphs[0].runs[0].font.color.rgb = RGBColor(*GREEN)
        if sub:
            p = tb.add_paragraph()
            p.text = sub
            p.runs[0].font.size = Pt(14)
            p.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    def footer(slide):
        tb = slide.shapes.add_textbox(Inches(0.6), Inches(7.0), Inches(12), Inches(0.3)).text_frame
        tb.word_wrap = True
        tb.text = f"{eng.code} · run #{run.run_no} · result hash {(run.result_hash or '')[:12]} · v{version_no}"
        tb.paragraphs[0].runs[0].font.size = Pt(9)
        tb.paragraphs[0].runs[0].font.color.rgb = RGBColor(0x88, 0x88, 0x88)

    # 1. title
    s = prs.slides.add_slide(blank)
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = RGBColor(*GREEN)
    if LOGO.exists():
        s.shapes.add_picture(str(LOGO), Inches(0.6), Inches(0.6), height=Inches(2.0))
    tb = s.shapes.add_textbox(Inches(0.6), Inches(3.2), Inches(12), Inches(2.5)).text_frame
    tb.word_wrap = True
    tb.text = "Double materiality assessment"
    tb.paragraphs[0].runs[0].font.size = Pt(40)
    tb.paragraphs[0].runs[0].font.bold = True
    tb.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for line in (f"{tenant.name} · financial year {eng.financial_year}",
                 f"Results of engine run #{run.run_no} · {datetime.now(timezone.utc):%d %B %Y}"):
        p = tb.add_paragraph()
        p.text = line
        p.runs[0].font.size = Pt(18)
        p.runs[0].font.color.rgb = RGBColor(0xCF, 0xE9, 0xC6)

    # 2. funnel
    s = prs.slides.add_slide(blank)
    f = sc["funnel"]
    title(s, "From the topic universe to the final list",
          f"{f.get('universe', 0)} topics screened, {f.get('rows', 0)} risk and opportunity rows scored")
    stages = [("Universe", "universe"), ("Pass Layer 1", "layer1_pass"), ("Keep (Layer 2)", "layer2_keep"),
              ("Lead after Layer 3", "layer3_lead"), ("Candidates", "candidates"), ("Scoring rows", "rows")]
    cd = CategoryChartData()
    cd.categories = [lbl for lbl, _ in stages]
    cd.add_series("Topics", [f.get(k, 0) for _, k in stages])
    ch = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.8), Inches(1.6), Inches(11.7), Inches(5.2), cd).chart
    ch.has_legend = False
    ch.has_title = False
    ch.plots[0].has_data_labels = True
    ch.plots[0].data_labels.font.size = Pt(14)
    ch.plots[0].series[0].format.fill.solid()
    ch.plots[0].series[0].format.fill.fore_color.rgb = RGBColor(*GREEN_2)
    ch.category_axis.reverse_order = True
    ch.category_axis.tick_labels.font.size = Pt(14)
    ch.value_axis.visible = False
    ch.value_axis.has_major_gridlines = False
    footer(s)

    # 3. matrix
    s = prs.slides.add_slide(blank)
    title(s, "Materiality matrix",
          f"Circles are risks, diamonds opportunities. High from score {th.get('high_score', 12)}, "
          f"Medium from {th.get('medium_score', 8)}")
    xy = XyChartData()
    for label, side in (("Risks", "risk"), ("Opportunities", "opportunity")):
        ser = xy.add_series(label)
        for r in sc["rows"]:
            if (r["side"] == "opportunity") == (side == "opportunity") and r["score"] is not None:
                ser.add_data_point(r["likelihood_chosen"], r["magnitude"])
    ch = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(0.8), Inches(1.6), Inches(8.2), Inches(5.3), xy).chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    for ax, name in ((ch.category_axis, "Likelihood"), (ch.value_axis, "Magnitude")):
        ax.minimum_scale, ax.maximum_scale = 1, 5
        ax.has_title = True
        ax.axis_title.text_frame.text = name
    for ser, (style, col) in zip(ch.plots[0].series, ((XL_MARKER_STYLE.CIRCLE, RED), (XL_MARKER_STYLE.DIAMOND, GREEN_2))):
        ser.marker.style = style
        ser.marker.size = 12
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = RGBColor(*col)
        ser.format.line.fill.background()
    tb = s.shapes.add_textbox(Inches(9.3), Inches(1.8), Inches(3.6), Inches(5)).text_frame
    tb.word_wrap = True
    tb.text = "Ratings"
    tb.paragraphs[0].runs[0].font.bold = True
    tb.paragraphs[0].runs[0].font.size = Pt(16)
    for k, col in (("High", RED), ("Medium", AMBER), ("Low", GREEN_2)):
        p = tb.add_paragraph()
        p.text = f"{k}: {sc['ratings'].get(k, 0)} rows"
        p.runs[0].font.size = Pt(16)
        p.runs[0].font.color.rgb = RGBColor(*col)
    footer(s)

    # 4. final list (top 12 per slide)
    rows = sc["rows"]
    for start in range(0, max(1, len(rows)), 12):
        s = prs.slides.add_slide(blank)
        title(s, "Final list" + (" (continued)" if start else ""), "Sorted by score; every number is from the run")
        chunk = rows[start:start + 12]
        tbl = s.shapes.add_table(len(chunk) + 1, 5, Inches(0.6), Inches(1.6), Inches(12.1),
                                 Emu(Inches(0.42) * (len(chunk) + 1))).table
        for i, h in enumerate(["Row", "Topic", "Side", "Score", "Rating"]):
            tbl.cell(0, i).text = h
            tbl.cell(0, i).fill.solid()
            tbl.cell(0, i).fill.fore_color.rgb = RGBColor(*GREEN)
        for j, r in enumerate(chunk, start=1):
            vals = [r["code"], r.get("name") or "–", r.get("side") or "–",
                    f"{r['score']:.2f}" if r["score"] is not None else "–", r.get("rating") or "Not scored"]
            for i, v in enumerate(vals):
                tbl.cell(j, i).text = v
                tbl.cell(j, i).text_frame.paragraphs[0].runs[0].font.size = Pt(13)
            run_ = tbl.cell(j, 4).text_frame.paragraphs[0].runs[0]
            run_.font.bold = True
            run_.font.color.rgb = RGBColor(*{"High": RED, "Medium": AMBER}.get(r["rating"], GREEN_2))
        for i, w in enumerate((1.4, 6.6, 1.6, 1.2, 1.3)):
            tbl.columns[i].width = Inches(w)
        footer(s)

    # 5. next steps
    s = prs.slides.add_slide(blank)
    title(s, "Next steps")
    tb = s.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(11.7), Inches(5.2)).text_frame
    tb.word_wrap = True
    items = []
    if sc["undecided"]:
        items.append(f"Decide the {len(sc['undecided'])} Medium rows in the validation workshop: "
                     + ", ".join(r["code"] for r in sc["undecided"]))
    if sc["open_docs"]:
        items.append(f"Close {len(sc['open_docs'])} open information requests: "
                     + ", ".join(d.code for d in sc["open_docs"][:10]) + ("…" if len(sc["open_docs"]) > 10 else ""))
    prov = [r["code"] for r in rows if r.get("provisional")]
    if prov:
        items.append(f"Confirm the provisional rows: {', '.join(prov)}")
    items += ["Draft the disclosures for the material topics (Word skeleton from the toolkit)",
              "Lead reviewer approves the results and releases the run to the bank"]
    for i, it in enumerate(items):
        p = tb.paragraphs[0] if i == 0 else tb.add_paragraph()
        p.text = f"{i + 1}.  {it}"
        p.runs[0].font.size = Pt(18)
        p.space_after = Pt(10)
    footer(s)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
