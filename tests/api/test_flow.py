"""End-to-end API tests: permissions, tenancy, audit rules, engine run, lineage, export."""

from urllib.parse import quote

from sqlalchemy import create_engine, text

from .conftest import login


def reason(text_):
    return {"X-Reason": quote(text_)}


def demo_engagement(client, h):
    engs = client.get("/engagements", headers=h).json()
    return next(e for e in engs if e["code"] == "DEMO-2026-01")


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_failures_lock_and_are_audited(client, admin):
    t = client.post("/admin/tenants", json={"code": "LCK", "name": "Lock bank"}, headers=admin).json()
    client.post("/admin/users", json={"email": "lock@example.com", "name": "L", "password": "Right-pass-123",
                                      "role": "bank_coordinator", "tenant_id": t["id"]}, headers=admin)
    for _ in range(5):
        assert client.post("/auth/login", json={"email": "lock@example.com", "password": "wrong"}).status_code == 401
    assert client.post("/auth/login", json={"email": "lock@example.com", "password": "Right-pass-123"}).status_code == 423
    ev = client.get("/audit", params={"action": "login_failed"}, headers=admin).json()
    assert len(ev) >= 5


def test_tenant_isolation(client, admin):
    other = client.post("/admin/tenants", json={"code": "OTH", "name": "Other bank"}, headers=admin).json()
    client.post("/admin/users", json={"email": "other@example.com", "name": "O", "password": "Other-pass-123",
                                      "role": "bank_coordinator", "tenant_id": other["id"]}, headers=admin)
    h = login(client, "other@example.com", "Other-pass-123")
    assert client.get("/engagements", headers=h).json() == []
    eng = demo_engagement(client, admin)
    assert client.get(f"/engagements/{eng['id']}", headers=h).status_code == 403
    assert client.get(f"/engagements/{eng['id']}/documents", headers=h).status_code == 403
    assert client.post("/admin/tenants", json={"code": "X", "name": "x"}, headers=h).status_code == 403


def test_consultant_must_be_member(client, admin):
    client.post("/admin/users", json={"email": "cons@example.com", "name": "C", "password": "Cons-pass-1234",
                                      "role": "consultant"}, headers=admin)
    h = login(client, "cons@example.com", "Cons-pass-1234")
    eng = demo_engagement(client, admin)
    assert client.get(f"/engagements/{eng['id']}", headers=h).status_code == 403
    users = client.get("/admin/users", headers=admin).json()
    uid = next(u["id"] for u in users if u["email"] == "cons@example.com")
    client.post(f"/engagements/{eng['id']}/members", json={"user_id": uid}, headers=admin)
    assert client.get(f"/engagements/{eng['id']}", headers=h).status_code == 200
    # consultants cannot export or approve
    assert client.post(f"/engagements/{eng['id']}/steps/4", json={"to": "Approved"}, headers=h).status_code == 403


def test_reason_required_and_history(client, admin):
    eng = demo_engagement(client, admin)
    rows = client.get(f"/engagements/{eng['id']}/rows", headers=admin).json()["rows"]
    row = rows[0]
    r = client.patch(f"/rows/{row['id']}", json={"financial": 5}, headers=admin)
    assert r.status_code == 422 and "reason_required" in r.json()["detail"]
    r = client.patch(f"/rows/{row['id']}", json={"financial": 5}, headers=admin | reason("Loss data from R01 p.12"))
    assert r.status_code == 200
    hist = client.get(f"/audit/history/{row['id']}", params={"field": "financial"}, headers=admin).json()
    assert hist[0]["old_value"] != 5 and hist[0]["new_value"] == 5 and hist[0]["reason"] == "Loss data from R01 p.12"


def test_signal_needs_citation(client, admin):
    eng = demo_engagement(client, admin)
    topics = client.get(f"/engagements/{eng['id']}/topics", headers=admin).json()["topics"]
    t = next(x for x in topics if x["code"] == "E04")  # filtered, no citations
    r = client.patch(f"/assessments/{t['id']}", json={"s1": 2}, headers=admin | reason("x"))
    assert r.status_code == 422 and "citation" in r.json()["detail"]


def test_preset_topics_locked(client, admin):
    eng = demo_engagement(client, admin)
    topics = client.get(f"/engagements/{eng['id']}/topics", headers=admin).json()["topics"]
    t = next(x for x in topics if x["code"] == "G01")
    r = client.patch(f"/assessments/{t['id']}", json={"l1_result": "Pass"}, headers=admin | reason("x"))
    assert r.status_code == 422


def test_approved_step_is_read_only_and_reopen(client, admin):
    eng = demo_engagement(client, admin)
    assert client.post(f"/engagements/{eng['id']}/steps/8", json={"to": "Approved"}, headers=admin).status_code == 200
    row = client.get(f"/engagements/{eng['id']}/rows", headers=admin).json()["rows"][0]
    r = client.patch(f"/rows/{row['id']}", json={"reach": 2}, headers=admin | reason("x"))
    assert r.status_code == 409
    assert client.post(f"/engagements/{eng['id']}/steps/8", json={"to": "Draft"}, headers=admin).status_code == 422
    assert client.post(f"/engagements/{eng['id']}/steps/8", json={"to": "Draft"},
                       headers=admin | reason("Workshop feedback")).status_code == 200
    assert client.patch(f"/rows/{row['id']}", json={"reach": 2}, headers=admin | reason("x")).status_code == 200


def test_run_lineage_reproduce_export(client, admin):
    eng = demo_engagement(client, admin)
    run = client.post(f"/engagements/{eng['id']}/runs", headers=admin).json()
    assert run["status"] == "done"
    full = client.get(f"/runs/{run['id']}", headers=admin).json()
    assert full["results"]["funnel"]["universe"] == 38
    assert sum(full["results"]["ratings"].values()) == full["results"]["funnel"]["rows"]
    row = full["results"]["rows"][0]
    lin = client.get(f"/runs/{run['id']}/lineage/row/{row['row_id']}", headers=admin).json()
    assert lin["result"]["score"] == row["score"]
    assert any(f["last_change"] for f in lin["factors"])
    rep = client.post(f"/runs/{run['id']}/reproduce", headers=admin).json()
    assert rep["identical"] and rep["input_hash_ok"]
    checks = client.get(f"/engagements/{eng['id']}/checks", headers=admin).json()
    assert [c for c in checks if c["severity"] == "error"] == []
    exp = client.post(f"/engagements/{eng['id']}/exports", json={"run_id": run["id"], "recipient": "CFO"}, headers=admin)
    assert exp.status_code == 200, exp.text
    e = exp.json()
    assert e["filename"] == "DEMO_Materiality_v1.xlsx" and len(e["sha256"]) == 64
    dl = client.get(f"/exports/{e['id']}/download", headers=admin)
    assert dl.status_code == 200 and dl.content[:2] == b"PK"


def test_q01_blocks_export(client, admin):
    eng = demo_engagement(client, admin)
    row = client.get(f"/engagements/{eng['id']}/rows", headers=admin).json()["rows"][0]
    client.patch(f"/rows/{row['id']}", json={"rationale": "The score of 8.7 is Low"}, headers=admin)
    run = client.post(f"/engagements/{eng['id']}/runs", headers=admin).json()
    r = client.post(f"/engagements/{eng['id']}/exports", json={"run_id": run["id"]}, headers=admin)
    assert r.status_code == 422 and "Q01" in str(r.json())
    client.patch(f"/rows/{row['id']}", json={"rationale": "Rated {row.rating}"}, headers=admin)


def test_audit_append_only_and_chain(client, admin):
    from app.config import get_settings

    eng = create_engine(get_settings().sqlalchemy_url)
    with eng.connect() as c:
        for sql in ("UPDATE audit_events SET reason='tamper' WHERE seq=1", "DELETE FROM audit_events WHERE seq=1"):
            try:
                c.execute(text(sql))
                c.commit()
                raise AssertionError("audit table accepted " + sql)
            except Exception as e:  # noqa: BLE001
                c.rollback()
                assert "append-only" in str(e)
    assert client.get("/audit/verify", headers=admin).json()["ok"] is True
    csv = client.get("/audit/export.csv", headers=admin)
    assert csv.status_code == 200 and "seq" in csv.text.splitlines()[0]


def test_upload_versions_and_citation_flag(client, admin):
    eng = demo_engagement(client, admin)
    docs = client.get(f"/engagements/{eng['id']}/documents", headers=admin).json()
    d = next(x for x in docs if x["status"] == "Requested")
    v1 = client.post(f"/documents/{d['id']}/upload", files={"file": ("a.txt", b"one")}, headers=admin).json()
    rows = client.get(f"/engagements/{eng['id']}/rows", headers=admin).json()["rows"]
    c = client.post(f"/engagements/{eng['id']}/citations", json={"object_type": "scoring_row", "object_id": rows[0]["id"],
                    "field": "rationale", "document_version_id": v1["id"], "page": "4"}, headers=admin).json()
    assert c["newer_version_available"] is False
    v2 = client.post(f"/documents/{d['id']}/upload", files={"file": ("a.txt", b"two")}, headers=admin).json()
    assert v2["version_no"] == 2 and v2["sha256"] != v1["sha256"]
    cites = client.get(f"/engagements/{eng['id']}/citations", params={"object_id": rows[0]["id"]}, headers=admin).json()
    assert cites[0]["newer_version_available"] is True and cites[0]["version_no"] == 1
    dl = client.get(f"/document-versions/{v1['id']}/download", headers=admin)
    assert dl.content == b"one"


def test_loanbook(client, admin):
    eng = demo_engagement(client, admin)
    csv = ("Contract,Client,NACE,Sector,Balance,Region,Maturity\n"
           "C1,K1,A01,Agriculture,1000000,Ararat,2030-01-01\n"
           "C2,K2,,Unknown,-500000,,2026-06-01\n"
           "C2,K3,F41,Construction,2000000,Yerevan,2027-01-01\n").encode()
    ins = client.post(f"/engagements/{eng['id']}/loanbook/inspect", files={"file": ("lb.csv", csv)}, headers=admin).json()
    assert ins["mapping"]["contract_id"] == "Contract" and ins["mapping"]["outstanding"] == "Balance"
    import json

    r = client.post(f"/engagements/{eng['id']}/loanbook", files={"file": ("lb.csv", csv)},
                    data={"mapping": json.dumps(ins["mapping"]), "as_of": "2026-12-31", "fs_total_loans": "3500000"},
                    headers=admin)
    assert r.status_code == 200, r.text
    ds = r.json()
    assert ds["total_outstanding"] == 3_500_000
    rules = {e["rule"] for e in ds["exceptions"]}
    assert {"Balance sign reversed", "Duplicate contract ID", "Missing NACE code"} <= rules
    assert ds["tables"]["reconciliation"]["within_tolerance"] is True


def test_create_event_has_object_id(client, admin):
    eng = demo_engagement(client, admin)
    c = client.post(f"/engagements/{eng['id']}/candidates", json={"name": "Audit probe", "side": "Risk"}, headers=admin).json()
    hist = client.get(f"/audit/history/{c['id']}", headers=admin).json()
    assert any(e["action"] == "create" for e in hist)
    rows = client.get(f"/engagements/{eng['id']}/rows", headers=admin).json()["rows"]
    probe = next(r for r in rows if r["candidate_id"] == c["id"])
    assert any(e["action"] == "create" for e in client.get(f"/audit/history/{probe['id']}", headers=admin).json())


def test_generated_jwt_secret_is_stored_once_and_reused(client, monkeypatch):
    from app import security
    from app.config import Settings, get_settings
    from app.db import engine
    from sqlalchemy import text

    deployed = Settings(environment="production", database_url=get_settings().database_url, jwt_secret=None)
    monkeypatch.setattr(security, "get_settings", lambda: deployed)
    monkeypatch.setattr(security, "_jwt_secret", None)
    first = security.jwt_secret()
    monkeypatch.setattr(security, "_jwt_secret", None)  # as after a restart, or in the worker
    assert security.jwt_secret() == first and len(first) >= 64
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM app_secrets")).scalar_one() == 1
