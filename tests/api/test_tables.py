"""US-15.1 generic Excel export and re-import with a diff preview."""

import io

from openpyxl import load_workbook

from .test_flow import demo_engagement


def _edit(content: bytes, fn) -> bytes:
    wb = load_workbook(io.BytesIO(content))
    fn(wb["Data"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _col(ws, header_start):
    return next(c.column for c in ws[1] if str(c.value).startswith(header_start))


def test_documents_roundtrip_preview_then_commit_with_one_reason(client, admin):
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    assert {t["key"] for t in client.get(f"/engagements/{eid}/tables", headers=admin).json()} >= {"documents", "rows"}
    spare = client.post(f"/engagements/{eid}/documents", json={"title": "Spare request"}, headers=admin).json()
    x = client.get(f"/engagements/{eid}/tables/documents.xlsx", headers=admin)
    assert x.status_code == 200 and x.content[:2] == b"PK"

    def change(ws):
        ws.cell(2, _col(ws, "Comment")).value = "Bulk edited"
        line = next(r[0].row for r in ws.iter_rows(min_row=2) if r[0].value == spare["code"])
        ws.cell(line, _col(ws, "Archive")).value = "yes"
        ws.append(["ZZ1", "New request from Excel", "Requested", "High"])
        ws.append(["ZZ2", "Bad status", "Maybe"])

    data = _edit(x.content, change)
    files = {"file": ("docs.xlsx", data)}
    p = client.post(f"/engagements/{eid}/tables/documents/import", files=files, headers=admin).json()
    assert len(p["added"]) == 1 and p["added"][0]["code"] == "ZZ1"
    assert len(p["changed"]) == 1 and p["changed"][0]["fields"][0]["new"] == "Bulk edited"
    assert len(p["archived"]) == 1 and len(p["problems"]) == 1 and not p["committed"]
    # problems block the commit
    r = client.post(f"/engagements/{eid}/tables/documents/import", files=files, data={"commit": "true"},
                    headers={**admin, "X-Reason": "Bulk update"})
    assert r.status_code == 422
    data = _edit(data, lambda ws: ws.delete_rows(ws.max_row))
    files = {"file": ("docs.xlsx", data)}
    r = client.post(f"/engagements/{eid}/tables/documents/import", files=files, data={"commit": "true"}, headers=admin)
    assert r.status_code == 422 and "reason_required" in r.text
    r = client.post(f"/engagements/{eid}/tables/documents/import", files=files, data={"commit": "true"},
                    headers={**admin, "X-Reason": "Bulk update after kick-off"})
    assert r.status_code == 200, r.text
    imp = r.json()
    assert imp["committed"] and imp["total_changes"] == 3
    ev = client.get("/audit", params={"engagement_id": eid, "request_id": f"import-{imp['import_id']}"},
                    headers=admin).json()
    assert {e["action"] for e in ev} >= {"create", "update", "archive", "import"}
    assert all(e["reason"] == "Bulk update after kick-off" for e in ev)
    # importing the same file again changes nothing
    again = client.post(f"/engagements/{eid}/tables/documents/import", files=files, headers=admin).json()
    assert again["total_changes"] == 0


def test_scoring_rows_validate_scores(client, admin):
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    x = client.get(f"/engagements/{eid}/tables/rows.xlsx", headers=admin)

    def change(ws):
        ws.cell(2, _col(ws, "Reach")).value = 9
        ws.append(["NOPE-R"])

    p = client.post(f"/engagements/{eid}/tables/rows/import", files={"file": ("r.xlsx", _edit(x.content, change))},
                    headers=admin).json()
    msgs = " ".join(m["message"] for m in p["problems"])
    assert "must be 1-5" in msgs and "cannot be added" in msgs
