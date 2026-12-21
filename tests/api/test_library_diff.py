"""US-3.11 compare two library versions."""


def test_library_diff_lists_topic_and_parameter_changes(client, admin):
    pub = next(v for v in client.get("/library/versions", headers=admin).json() if v["status"] == "Published")
    new = client.post("/library/versions", json={"code": "DIFF-TEST", "from_version_id": pub["id"]}, headers=admin)
    assert new.status_code == 200, new.text
    nid = new.json()["id"]
    d = client.get(f"/library/versions/{nid}", headers=admin).json()
    t = d["topics"][0]
    assert client.patch(f"/library/topics/{t['id']}", json={"name": t["name"] + " (renamed)",
                        "row_version": t["row_version"]}, headers=admin).status_code == 200
    assert client.post(f"/library/versions/{nid}/topics", json={"code": "ZZ99", "name": "New IFRS S2 amendment"},
                       headers=admin).status_code == 200
    params = d["version"]["parameters"]
    params["thresholds"]["high_score"] = params["thresholds"]["high_score"] + 0.5
    r = client.put(f"/library/versions/{nid}/parameters", json={"parameters": params,
                   "row_version": d["version"]["row_version"]}, headers={**admin, "X-Reason": "Recalibration"})
    assert r.status_code == 200, r.text
    diff = client.get(f"/library/versions/{pub['id']}/diff/{nid}", headers=admin).json()
    assert [x["code"] for x in diff["topics"]["added"]] == ["ZZ99"]
    ch = next(x for x in diff["topics"]["changed"] if x["code"] == t["code"])
    assert ch["changes"][0]["field"] == "name" and ch["changes"][0]["after"].endswith("(renamed)")
    assert any(p["key"] == "thresholds.high_score" for p in diff["parameters"])
    assert diff["requirements"]["added"] == [] and diff["peers"]["changed"] == []
