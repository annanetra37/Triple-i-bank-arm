"""US-7.1 value-chain map, US-8.4 evidence gaps, US-10.3 sub-topics follow their lead."""

from .test_flow import demo_engagement


def test_value_chain_counts_topics_passing_layer1_per_node(client, admin):
    eng = demo_engagement(client, admin)
    vc = client.get(f"/engagements/{eng['id']}/value-chain", headers=admin).json()
    codes = [n["code"] for n in vc["nodes"]]
    assert len(codes) == 29 and codes[:2] == ["U1", "U2"] and codes[-1] == "D11"
    assert vc["stages"] == ["Upstream", "Core", "Downstream"]
    c3 = next(n for n in vc["nodes"] if n["code"] == "C3")
    assert c3["passing_count"] > 0 and all(t["result"] for t in c3["topics"])
    # editing facts on a node is audited
    r = client.patch(f"/value-chain-nodes/{c3['id']}", json={"facts": "Lends mainly to SMEs and agriculture",
                     "row_version": c3["row_version"]}, headers=admin)
    assert r.status_code == 200 and r.json()["facts"].startswith("Lends")
    hist = client.get("/audit", params={"object_id": c3["id"]}, headers=admin).json()
    assert any(e["field"] == "facts" for e in hist)


def test_evidence_gap_links_and_creates_requests(client, admin):
    eng = demo_engagement(client, admin)
    topics = client.get(f"/engagements/{eng['id']}/topics", headers=admin).json()["topics"]
    t = topics[0]
    r = client.post(f"/assessments/{t['id']}/evidence-gap", json={"title": "Flood exposure of collateral",
                    "note": "No data on collateral in flood zones"}, headers=admin)
    assert r.status_code == 200, r.text
    doc = r.json()["document"]
    assert doc["code"].startswith("G") and t["code"] in doc["linked_topic_codes"] and doc["status"] == "Requested"
    gaps = client.get(f"/engagements/{eng['id']}/evidence-gaps", headers=admin).json()
    g = next(x for x in gaps if x["code"] == t["code"])
    assert g["open"] >= 1 and g["note"].startswith("No data")


def test_subtopic_follows_its_lead_candidate(client, admin):
    eng = demo_engagement(client, admin)
    eid = eng["id"]
    topics = client.get(f"/engagements/{eid}/topics", headers=admin).json()["topics"]
    lead = next(t for t in topics if t["candidate_id"] and t["is_lead"])
    sub = next(t for t in topics if t["id"] != lead["id"] and t["verdict"] != "Merge" and t["l1_result"] == "Pass"
               and not t["is_lead"])
    r = client.patch(f"/assessments/{sub['id']}", json={"verdict": "Merge", "merge_target_code": lead["code"],
                     "row_version": sub["row_version"]}, headers={**admin, "X-Reason": "Part of the lead topic"})
    assert r.status_code == 200, r.text
    after = {t["id"]: t for t in client.get(f"/engagements/{eid}/topics", headers=admin).json()["topics"]}
    assert after[sub["id"]]["candidate_id"] == lead["candidate_id"] and after[sub["id"]]["is_lead"] is False
    hist = client.get("/audit", params={"object_id": sub["id"]}, headers=admin).json()
    assert any(e["field"] == "candidate_id" for e in hist)
