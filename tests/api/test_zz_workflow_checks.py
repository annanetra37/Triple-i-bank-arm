"""Q08, Q14, Q15 (workshop decisions, US-13.2) and Q16. Named zz so it runs last: it changes the shared demo."""

from .test_flow import demo_engagement, reason


def codes(client, admin, eid, code):
    return [c for c in client.get(f"/engagements/{eid}/checks", headers=admin).json() if c["code"] == code]


def test_q14_links_to_unknown_topics_and_requests(client, admin):
    eid = demo_engagement(client, admin)["id"]
    d = client.get(f"/engagements/{eid}/documents", headers=admin).json()[0]
    r = client.patch(f"/documents/{d['id']}", json={"linked_topic_codes": ["NOPE99"], "row_version": d["row_version"]},
                     headers=admin)
    assert r.status_code == 200, r.text
    q = codes(client, admin, eid, "Q14")
    assert q and q[0]["severity"] == "error" and "NOPE99" in q[0]["message"]
    client.patch(f"/documents/{d['id']}", json={"linked_topic_codes": []}, headers=admin)
    assert codes(client, admin, eid, "Q14") == []


def test_q16_reopened_step(client, admin):
    eid = demo_engagement(client, admin)["id"]
    assert client.post(f"/engagements/{eid}/steps/0", json={"to": "Approved"}, headers=admin).status_code == 200
    assert [i for i in codes(client, admin, eid, "Q16") if i["object_code"] == "0"] == []
    assert client.post(f"/engagements/{eid}/steps/0", json={"to": "Draft"},
                       headers=admin | reason("Profile figures updated")).status_code == 200
    q = [i for i in codes(client, admin, eid, "Q16") if i["object_code"] == "0"]
    assert q and q[0]["severity"] == "warning" and q[0]["object_code"] == "0"
    assert client.post(f"/engagements/{eid}/steps/0", json={"to": "Approved"}, headers=admin).status_code == 200
    assert [i for i in codes(client, admin, eid, "Q16") if i["object_code"] == "0"] == []


def test_q15_medium_rows_need_a_decision_before_validated(client, admin):
    eid = demo_engagement(client, admin)["id"]
    q = codes(client, admin, eid, "Q15")
    assert q and all(i["severity"] == "warning" for i in q)
    r = client.post(f"/engagements/{eid}/status", json={"status": "Validated"}, headers=admin | reason("Workshop held"))
    assert r.status_code == 422 and "Q15" in r.text
    rows = {x["id"]: x for x in client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"]}
    bad = client.post(f"/rows/{q[0]['object_id']}/decision", json={"decision": "Report"}, headers=admin)
    assert bad.status_code == 422
    for i in q:
        r = client.post(f"/rows/{i['object_id']}/decision", json={
            "decision": "Describe under risk management", "decision_maker": "CRO",
            "decision_rationale": "Agreed in the validation workshop", "row_version": rows[i["object_id"]]["row_version"]},
            headers=admin)
        assert r.status_code == 200, r.text
    assert codes(client, admin, eid, "Q15") == []
    ok = client.post(f"/engagements/{eid}/status", json={"status": "Validated"}, headers=admin | reason("Workshop held"))
    assert ok.status_code == 200, ok.text
    assert client.post(f"/engagements/{eid}/status", json={"status": "In progress"},
                       headers=admin | reason("Back to work for the tests")).status_code == 200


def test_q08_tampered_export_is_flagged(client, admin):
    from app import storage
    from app.db import SessionLocal
    from app.models import Export

    eid = demo_engagement(client, admin)["id"]
    import uuid

    from app.jobs import create_export
    from app.models import Engagement, Run

    run = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    with SessionLocal() as db:  # export directly: earlier tests leave unrelated export-blocking errors
        r = db.get(Run, uuid.UUID(run["id"]))
        x = create_export(db, db.get(Engagement, r.engagement_id), r, None, [], "test")
        db.commit()
        xid = x.id
    assert codes(client, admin, eid, "Q08") == []
    with SessionLocal() as db:
        x = db.get(Export, xid)
        storage.put(db, x.storage_key, b"not a workbook", "application/octet-stream")
        db.commit()
    q = codes(client, admin, eid, "Q08")
    assert q and q[0]["severity"] == "error"


def test_workshop_mode_tags_changes_and_pack_downloads(client, admin):
    import io

    from openpyxl import load_workbook

    eid = demo_engagement(client, admin)["id"]
    r = client.post(f"/engagements/{eid}/workshop", json={"on": True}, headers=admin)
    assert r.status_code == 200 and r.json()["workshop_mode"] is True
    d = client.get(f"/engagements/{eid}/documents", headers=admin).json()[0]
    client.patch(f"/documents/{d['id']}", json={"comment": "Discussed in the workshop"}, headers=admin)
    ev = client.get("/audit", params={"object_id": d["id"]}, headers=admin).json()
    assert ev[0]["field"] == "comment" and ev[0]["reason"].startswith("[workshop]")
    end = client.post(f"/engagements/{eid}/workshop", json={"on": False}, headers=admin).json()
    assert end["workshop_mode"] is False and "Run the engine" in end["message"]
    client.patch(f"/documents/{d['id']}", json={"comment": "After the workshop"}, headers=admin)
    ev = client.get("/audit", params={"object_id": d["id"]}, headers=admin).json()
    assert not (ev[0]["reason"] or "").startswith("[workshop]")
    run = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    x = client.get(f"/runs/{run['id']}/workshop-pack.xlsx", headers=admin)
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert {"Final list", "Matrix", "Borderline rows", "Open evidence", "Decision sheet"} <= set(wb.sheetnames)
    assert wb["Decision sheet"].max_row - 1 == (run["ratings"] or {}).get("Medium", 0)
