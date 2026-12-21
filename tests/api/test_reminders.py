"""US-5.8 reminders for overdue requests."""

from .test_flow import demo_engagement


def test_overdue_requests_remind_the_bank_once_a_week(client, admin, monkeypatch):
    from app import mailer, reminders
    from app.db import SessionLocal

    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)) or True)
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    client.post("/admin/users", json={"email": "coord.rem@example.com", "name": "Coordinator", "password": "Right-pass-123",
                                      "role": "bank_coordinator", "tenant_id": eng["tenant_id"]}, headers=admin)
    d = client.post(f"/engagements/{eid}/documents", json={"title": "Overdue policy", "status": "Requested",
                    "due_at": "2026-01-15T00:00:00Z", "bank_owner": "Risk team <risk.owner@example.com>"},
                    headers=admin).json()
    r = client.post(f"/engagements/{eid}/reminders", headers=admin).json()
    assert r["reminded"] >= 1 and "coord.rem@example.com" in r["recipients"] and "risk.owner@example.com" in r["recipients"]
    assert d["code"] in sent[-1][2]
    ev = client.get("/audit", params={"object_id": d["id"], "action": "reminder"}, headers=admin).json()
    assert len(ev) == 1
    n = len(sent)
    with SessionLocal() as db:  # nightly: already reminded today, so nothing new for this engagement
        out = reminders.run_all(db)
    demo = next(x for x in out if x["engagement"] == eng["code"])
    assert demo["reminded"] == 0 and len(sent) == n
