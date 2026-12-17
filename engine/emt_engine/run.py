"""Full engine run: snapshot -> results (US-11.4, US-2.7)."""

from __future__ import annotations

import hashlib
import json

from .checks import run_checks
from .layers import layer2_strength, layer3_outcome, suggested_verdict
from .scoring import distance_to_high, score_row

ENGINE_VERSION = "0.1.0"


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def snapshot_hash(obj) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def run_engine(snapshot: dict) -> dict:
    params = snapshot["parameters"]
    topics = snapshot.get("topics", [])
    peer_ids = {p["id"] for p in snapshot.get("peers", [])}
    peer_scores: dict[str, list[int]] = {}
    for ps in snapshot.get("peer_scores", []):
        if ps["peer_id"] in peer_ids:
            peer_scores.setdefault(ps["topic_id"], []).append(int(ps["score"]))

    topic_results = []
    for t in topics:
        l2 = layer2_strength(t, params)
        l3 = layer3_outcome(t, peer_scores.get(t["topic_id"], []), params)
        topic_results.append({
            "topic_id": t["topic_id"],
            "assessment_id": t.get("assessment_id"),
            "code": t["code"],
            "name": t.get("name"),
            "l1_result": t.get("l1_result"),
            "layer2": l2,
            "suggested_verdict": suggested_verdict(l2["strength"]),
            "verdict": t.get("verdict"),
            "critical_rule_applied": bool(t.get("critical_rule_applied")),
            **l3,
            "candidate_id": t.get("candidate_id"),
        })

    cand_by_id = {c["id"]: c for c in snapshot.get("candidates", [])}
    rows_out = []
    for r in snapshot.get("rows", []):
        res = score_row(r, params)
        cand = cand_by_id.get(r.get("candidate_id"), {})
        rows_out.append({
            "row_id": r["id"],
            "code": r.get("code"),
            "candidate_id": r.get("candidate_id"),
            "candidate_code": cand.get("code"),
            "name": r.get("name") or cand.get("name"),
            "side": r.get("side"),
            "provisional": bool(r.get("provisional")) or bool(r.get("open_requests")),
            **res,
            "distance_to_high": distance_to_high(r, params),
        })

    # Topic journey: one end status per universe topic (US-15.4).
    cand_codes = {c["id"]: c["code"] for c in snapshot.get("candidates", [])}
    journey = []
    for t in topic_results:
        role = t["final_role"]
        if role in ("Enabler", "Core"):
            status = role
        elif t["l1_result"] == "Filter out":
            status = "Filtered out at Layer 1"
        elif not t["l1_result"]:
            status = "Not screened"
        elif role == "Lead":
            status = f"Lead in {cand_codes.get(t['candidate_id'], '(no candidate)')}"
        elif role == "Sub-topic":
            status = "Sub-topic"
        else:
            status = "Not material after Layer 3"
        journey.append({"topic_id": t["topic_id"], "code": t["code"], "status": status})

    ratings = {"High": 0, "Medium": 0, "Low": 0}
    for r in rows_out:
        if r["rating"] in ratings:
            ratings[r["rating"]] += 1

    l1_pass = [t for t in topic_results if t["l1_result"] in ("Pass", "Pass - conditional")]
    funnel = {
        "universe": len(topic_results),
        "layer1_pass": len(l1_pass),
        "layer2_keep": sum(1 for t in l1_pass if t["verdict"] == "Keep"),
        "layer2_tentative": sum(1 for t in l1_pass if t["verdict"] == "Tentative"),
        "layer3_lead": sum(1 for t in topic_results if t["final_role"] == "Lead"),
        "candidates": len(snapshot.get("candidates", [])),
        "rows": len(rows_out),
    }
    layer3_numbers: dict[str, int] = {}
    for t in topic_results:
        layer3_numbers[t["outcome"]] = layer3_numbers.get(t["outcome"], 0) + 1

    results = {
        "engine_version": ENGINE_VERSION,
        "topics": topic_results,
        "rows": rows_out,
        "ratings": ratings,
        "funnel": funnel,
        "layer3_in_numbers": layer3_numbers,
        "topic_journey": journey,
    }
    results["checks"] = run_checks(snapshot, results)
    return results
