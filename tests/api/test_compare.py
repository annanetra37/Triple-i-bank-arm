"""US-2.9 compare two runs with the reasons from the log."""

from .test_flow import demo_engagement, reason


def test_compare_runs_shows_changed_inputs_with_reasons(client, admin):
    eid = demo_engagement(client, admin)["id"]
    a = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    row = client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"][0]
    new = 1 if row["reach"] != 1 else 2
    r = client.patch(f"/rows/{row['id']}", json={"reach": new, "row_version": row["row_version"]},
                     headers=admin | reason("Bank data shows fewer clients affected"))
    if r.status_code == 409 or "Step" in r.text:  # step 8 approved by an earlier test: reopen it
        client.post(f"/engagements/{eid}/steps/8", json={"to": "Draft"}, headers=admin | reason("Compare test"))
        row = client.get(f"/engagements/{eid}/rows", headers=admin).json()["rows"][0]
        r = client.patch(f"/rows/{row['id']}", json={"reach": new, "row_version": row["row_version"]},
                         headers=admin | reason("Bank data shows fewer clients affected"))
    assert r.status_code == 200, r.text
    b = client.post(f"/engagements/{eid}/runs", headers=admin).json()
    c = client.get(f"/runs/{b['id']}/compare/{a['id']}", headers=admin).json()
    assert c["a"]["run_no"] < c["b"]["run_no"]
    x = next(x for x in c["rows"] if x["code"] == row["code"])
    assert x["status"] == "changed"
    inp = next(i for i in x["inputs"] if i["field"] == "reach")
    assert inp["after"] == new and inp["changes"][-1]["reason"] == "Bank data shows fewer clients affected"
    assert all(y["status"] == "same" for y in c["rows"] if y["code"] != row["code"])
