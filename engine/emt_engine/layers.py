"""Layer 2 (bank evidence) and Layer 3 (peers) rules (US-8.1-8.3, US-9.2)."""

from __future__ import annotations

from .params import SIGNALS


def effective_signals(topic: dict) -> dict:
    """Signals with the critical-topic rule applied: the flagged signal counts 0 -> 1 (US-8.2)."""
    sig = {s: int(topic.get(s) or 0) for s in SIGNALS}
    crit = topic.get("critical_signal")
    if topic.get("critical_rule_applied") and crit in sig and sig[crit] == 0:
        sig[crit] = 1
    return sig


def layer2_strength(topic: dict, params: dict) -> dict:
    p = params["layer2"]
    sig = effective_signals(topic)
    total = sum(sig.values())
    twos = sum(1 for v in sig.values() if v == 2)
    if total >= p["strong_total"] and twos >= p["strong_min_twos"]:
        strength = "Strong"
    elif total >= p["moderate_total"]:
        strength = "Moderate"
    else:
        strength = "Weak"
    return {"total": total, "twos": twos, "strength": strength, "signals": sig}


def suggested_verdict(strength: str) -> str:
    return {"Strong": "Keep", "Moderate": "Tentative", "Weak": "Drop"}[strength]


def layer3_outcome(topic: dict, peer_scores: list[int], params: dict) -> dict:
    """Outcome and final role from the rules.

    Rule set (configurable threshold `layer3.lead_peers_at_2`):
    - Library preset Enabler / Core stay Enabler / Core.
    - Topics filtered out in Layer 1 are Not material.
    - Verdict Merge -> Sub-topic (No change).
    - Peers at 2 >= threshold: Keep -> Confirmed (Lead); otherwise -> Added (Lead).
    - Below threshold: Keep -> Kept - bank-specific (Lead);
      not kept but flagged IFRS S2 relevant -> Kept - IFRS S2 relevance (Lead);
      otherwise No change (Not material).
    An override (role + reason code + text) replaces the computed role.
    """
    at2 = sum(1 for s in peer_scores if s == 2)
    ge1 = sum(1 for s in peer_scores if s >= 1)
    preset = topic.get("preset_role")
    verdict = topic.get("verdict")
    l1 = topic.get("l1_result")
    th = params["layer3"]["lead_peers_at_2"]

    if preset in ("Enabler", "Core"):
        outcome, role = "No change", preset
    elif l1 == "Filter out":
        outcome, role = "No change", "Not material"
    elif verdict == "Merge":
        outcome, role = "No change", "Sub-topic"
    elif at2 >= th:
        outcome, role = ("Confirmed", "Lead") if verdict == "Keep" else ("Added", "Lead")
    elif verdict == "Keep":
        outcome, role = "Kept - bank-specific", "Lead"
    elif topic.get("s2_relevant"):
        outcome, role = "Kept - IFRS S2 relevance", "Lead"
    else:
        outcome, role = "No change", "Not material"

    computed_role = role
    if topic.get("l3_override_role"):
        role = topic["l3_override_role"]
    return {
        "peers_at_2": at2,
        "peers_ge_1": ge1,
        "outcome": outcome,
        "computed_role": computed_role,
        "final_role": role,
        "overridden": role != computed_role,
    }
