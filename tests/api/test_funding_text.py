"""US-6.5 funding sources, US-11.8 rationale templates in the export."""

import io

from openpyxl import load_workbook

from .test_flow import demo_engagement


def test_funding_source_allocates_to_one_opportunity_row(client, admin):
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    d = client.get(f"/engagements/{eid}/funding-sources", headers=admin).json()
    assert d["tags"] == ["Green", "MSME", "Other"] and d["opportunity_rows"]
    opp = d["opportunity_rows"][0]
    s = client.post(f"/engagements/{eid}/funding-sources", json={"code": "f01", "name": "IFI green credit line",
                    "amount": 5_000_000_000}, headers=admin)
    assert s.status_code == 200, s.text
    s = s.json()
    assert s["code"] == "F01" and s["tag"] == "Green"
    assert client.post(f"/engagements/{eid}/funding-sources", json={"code": "F01", "name": "x"},
                       headers=admin).status_code == 409
    r = client.patch(f"/funding-sources/{s['id']}", json={"allocated_row_id": opp["id"], "row_version": s["row_version"]},
                     headers=admin)
    assert r.status_code == 200, r.text
    rows = {x["id"]: x for x in client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"]}
    assert rows[opp["id"]]["funding_sources"] == ["F01"]
    risk = next(x for x in rows.values() if x["side"] == "risk")
    bad = client.patch(f"/funding-sources/{s['id']}", json={"allocated_row_id": risk["id"]}, headers=admin)
    assert bad.status_code == 422
    # re-allocating needs a reason and moves the code
    other = d["opportunity_rows"][1]
    cur = client.get(f"/engagements/{eid}/funding-sources", headers=admin).json()["sources"][0]
    assert client.patch(f"/funding-sources/{s['id']}", json={"allocated_row_id": other["id"],
                        "row_version": cur["row_version"]}, headers=admin).status_code == 422
    assert client.patch(f"/funding-sources/{s['id']}", json={"allocated_row_id": other["id"],
                        "row_version": cur["row_version"]},
                        headers={**admin, "X-Reason": "Line finances the other product"}).status_code == 200
    rows = {x["id"]: x for x in client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"]}
    assert rows[opp["id"]]["funding_sources"] == [] and rows[other["id"]]["funding_sources"] == ["F01"]


def test_rationale_placeholders_preview_and_export(client, admin):
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    row = client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"][0]
    text = "Rated {row.rating} with a score of {row.score}; see {nope.thing}."
    p = client.post(f"/engagements/{eid}/render-text", json={"text": text, "row_id": row["id"]}, headers=admin).json()
    assert row["preview"]["rating"] in p["text"] and f"{row['preview']['score']:.2f}" in p["text"]
    assert p["unknown"] == ["{nope.thing}"]
    assert client.patch(f"/rows/{row['id']}", json={"rationale": text, "row_version": row["row_version"]},
                        headers=admin).status_code == 200
    checks = client.get(f"/engagements/{eid}/checks", headers=admin).json()
    assert any(c["code"] == "Q01" and c["severity"] == "warning" and "{nope.thing}" in c["message"] for c in checks)
    run = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    # Build the client workbook from the run directly: other tests share the demo engagement and may leave
    # unrelated export-blocking errors behind; the export gate itself is covered in test_flow.
    import uuid as _uuid

    from app.db import SessionLocal
    from app.jobs import build_workbook
    from app.models import Engagement, Run, Tenant

    with SessionLocal() as db:
        r = db.get(Run, _uuid.UUID(run["id"]))
        e = db.get(Engagement, r.engagement_id)
        data = build_workbook(e, db.get(Tenant, e.tenant_id), r, _uuid.uuid4(), 99, [], "test")
    ws = load_workbook(io.BytesIO(data))["Narrative"]
    found = [x for x in ws.iter_rows(min_row=2, values_only=True) if x[0] == row["code"]]
    assert found and "{row.score}" not in found[0][4] and f"{row['preview']['score']:.2f}" in found[0][4]
