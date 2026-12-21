"""US-15.6 Word report skeleton and US-15.7 slide pack, recorded in the export register."""

import io
import uuid

from .test_flow import demo_engagement


def _export(client, admin, kind):
    from app.db import SessionLocal
    from app.jobs import create_export
    from app.models import Engagement, Run

    eid = demo_engagement(client, admin)["id"]
    run = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    with SessionLocal() as db:  # direct: other tests share the demo and may leave export-blocking errors
        r = db.get(Run, uuid.UUID(run["id"]))
        x = create_export(db, db.get(Engagement, r.engagement_id), r, "CFO", [], "test", kind)
        db.commit()
        xid = str(x.id)
    return eid, run, xid


def test_word_report_by_pillar_with_numbers_and_gaps(client, admin):
    from docx import Document

    eid, run, xid = _export(client, admin, "word_report")
    dl = client.get(f"/exports/{xid}/download", headers=admin)
    assert dl.status_code == 200 and "wordprocessingml" in dl.headers["content-type"]
    text = "\n".join(p.text for p in Document(io.BytesIO(dl.content)).paragraphs)
    for h in ("Governance", "Strategy", "Risk management", "Metrics and targets", "Appendix: lineage references"):
        assert h in text
    assert "[GAP:" in text and run["id"] in text and "with reference to IFRS S1" in text
    full = client.get(f"/runs/{run['id']}", headers=admin).json()
    high = [r for r in full["results"]["rows"] if r["rating"] == "High"]
    assert all(f"{r['score']:.2f}" in text for r in high)
    reg = client.get(f"/engagements/{eid}/exports", headers=admin).json()
    assert any(e["id"] == xid and e["kind"] == "word_report" and e["filename"].endswith(".docx") for e in reg)


def test_slide_pack_has_funnel_matrix_list_next_steps(client, admin):
    from pptx import Presentation

    _, run, xid = _export(client, admin, "slide_pack")
    dl = client.get(f"/exports/{xid}/download", headers=admin)
    prs = Presentation(io.BytesIO(dl.content))
    titles = [next((sh.text_frame.text.split("\n")[0] for sh in s.shapes if sh.has_text_frame), "") for s in prs.slides]
    assert titles[0].startswith("Double materiality") or "Double materiality" in " ".join(titles)
    for t in ("From the topic universe", "Materiality matrix", "Final list", "Next steps"):
        assert any(x.startswith(t) for x in titles), (t, titles)
    charts = [sh for s in prs.slides for sh in s.shapes if sh.has_chart]
    assert len(charts) == 2
